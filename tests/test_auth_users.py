"""User editing and authentication unit tests; all database access is mocked."""
import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from jose import jwt
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api import auth, deps
from app.core import security
from app.core.config import settings
from app.models.models import Role, User
from app.schemas.user import UserBase, UserCreate, UserUpdate


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock(spec=Session)
        self.user = User(id=42, username="original", hashed_password="stored", role=Role.ADMIN)

    def login(self):
        self.db.query.return_value.filter.return_value.first.return_value = self.user
        form = SimpleNamespace(username=self.user.username, password="password")
        with patch.object(security, "verify_password", return_value=True) as verify:
            result = auth.login_access_token(db=self.db, form_data=form)
        verify.assert_called_once_with("password", "stored")
        expression = self.db.query.return_value.filter.call_args.args[0]
        self.assertTrue(expression.left.compare(User.username.__clause_element__()))
        self.assertEqual(expression.right.value, form.username)
        self.assertEqual(result["token_type"], "bearer")
        return result["access_token"]

    def test_login_and_existing_token_survive_rename_and_name_reuse(self):
        token = self.login()
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        self.assertEqual(payload["sub"], "42")
        self.assertEqual(payload["token_version"], 2)
        self.assertIs(type(payload["token_version"]), int)
        self.assertIn("exp", payload)
        users = {42: self.user}

        def by_id(expression):
            self.assertTrue(expression.left.compare(User.id.__clause_element__()))
            return SimpleNamespace(first=lambda: users.get(expression.right.value))

        self.db.query.return_value.filter.side_effect = by_id
        self.assertIs(deps.get_current_user(db=self.db, token=token), self.user)
        update_db = MagicMock(spec=Session)
        update_db.query.return_value.options.return_value.filter.return_value.first.return_value = self.user
        update_db.query.return_value.filter.return_value.first.return_value = None
        auth.admin_update_user(user_id=42, db=update_db,
                               user_in=UserUpdate(username=" renamed "), current_user=self.user)
        self.assertEqual(self.user.username, "renamed")
        users[43] = User(id=43, username="original", role=Role.ADMIN)
        self.assertIs(deps.get_current_user(db=self.db, token=token), self.user)
        self.db.query.return_value.filter.side_effect = None
        new_token = self.login()
        self.db.query.return_value.filter.side_effect = by_id
        self.assertIs(deps.get_current_user(db=self.db, token=new_token), self.user)
        del users[42]
        with self.assertRaises(HTTPException) as error:
            deps.get_current_user(db=self.db, token=token)
        self.assertEqual(error.exception.status_code, 401)

    def test_login_rejects_missing_user_and_wrong_password(self):
        for user in (None, self.user):
            with self.subTest(user=user):
                self.db.query.return_value.filter.return_value.first.return_value = user
                with patch.object(security, "verify_password", return_value=False):
                    with self.assertRaises(HTTPException) as error:
                        auth.login_access_token(db=self.db, form_data=SimpleNamespace(
                            username="original", password="wrong"))
                self.assertEqual(error.exception.status_code, 401)
                self.assertEqual(error.exception.headers, {"WWW-Authenticate": "Bearer"})

    def test_legacy_and_invalid_claims_rejected_without_database_lookup(self):
        claims = [{"sub": name} for name in ("original", "42")]
        claims += [{"sub": "42", "token_version": version}
                   for version in (None, 1, 3, "2", 2.0, True)]
        claims += [{"sub": subject, "token_version": 2}
                   for subject in (None, 42, "", "original", "-1", "0", "1.5", " 42", "2147483648")]
        claims += [{"token_version": 2}]
        for payload in claims:
            with self.subTest(payload=payload):
                token = security.create_access_token(payload)
                with self.assertRaises(HTTPException) as error:
                    deps.get_current_user(db=self.db, token=token)
                self.assertEqual(error.exception.status_code, 401)
                self.assertEqual(error.exception.headers, {"WWW-Authenticate": "Bearer"})
        self.db.query.assert_not_called()

    def test_invalid_expired_and_wrong_signature_tokens(self):
        claims = {"sub": "42", "token_version": 2}
        tokens = ["invalid", security.create_access_token(claims, timedelta(seconds=-1)),
                  jwt.encode(claims, "wrong-key", algorithm=settings.ALGORITHM)]
        for token in tokens:
            with self.subTest(token=token), self.assertRaises(HTTPException) as error:
                deps.get_current_user(db=self.db, token=token)
            self.assertEqual(error.exception.status_code, 401)
        self.db.query.assert_not_called()


class UsernameTests(unittest.TestCase):
    def test_input_names_trimmed_and_length_checked_after_trim(self):
        for schema in (UserCreate, UserUpdate):
            for name in ("alice", "a" * 50, "42"):
                with self.subTest(schema=schema, name=name):
                    value = schema(username=f" \t{name}\n ", password="pw", role=Role.ADMIN)
                    self.assertEqual(value.username, name)

    def test_empty_whitespace_and_overlong_names_rejected(self):
        for schema in (UserCreate, UserUpdate):
            for name in ("", " \t\n", "a" * 51):
                with self.subTest(schema=schema, name=name), self.assertRaises(ValidationError):
                    schema(username=name, password="pw", role=Role.ADMIN)

    def test_update_name_optional_and_output_not_restricted(self):
        self.assertIsNone(UserUpdate().username)
        self.assertIsNone(UserUpdate(username=None).username)
        for name in ("", " padded ", "a" * 51):
            self.assertEqual(UserBase(username=name).username, name)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock(spec=Session)
        self.user = User(id=42, username="original", hashed_password="stored",
                         role=Role.GESTOR, sector_id=1)
        self.admin = User(id=1, username="admin", role=Role.ADMIN)
        self.db.query.return_value.options.return_value.filter.return_value.first.return_value = self.user

    def update(self, **values):
        return auth.admin_update_user(user_id=42, db=self.db, user_in=UserUpdate(**values),
                                      current_user=self.admin)

    def test_empty_password_preserves_hash_and_updates_role_group(self):
        with patch.object(security, "get_password_hash") as hash_password:
            result = self.update(password="", role=Role.SECTOR_MANAGER, sector_id=2)
        hash_password.assert_not_called()
        self.assertEqual(result.hashed_password, "stored")
        self.assertEqual(result.role, Role.SECTOR_MANAGER)
        self.assertEqual(result.sector_id, 2)
        self.db.commit.assert_called_once()

    def test_omitted_password_and_group_preserved(self):
        self.update(role=Role.SECTOR_MANAGER)
        self.assertEqual(self.user.hashed_password, "stored")
        self.assertEqual(self.user.sector_id, 1)

    def test_new_password_hashed_and_nonoperational_group_cleared(self):
        with patch.object(security, "get_password_hash", return_value="new-hash") as hash_password:
            self.update(password="new-password", role=Role.CHIEF, sector_id=None)
        hash_password.assert_called_once_with("new-password")
        self.assertEqual(self.user.hashed_password, "new-hash")
        self.assertEqual(self.user.role, Role.CHIEF)
        self.assertIsNone(self.user.sector_id)

    def test_operational_group_cannot_be_cleared(self):
        with self.assertRaises(HTTPException) as error:
            self.update(sector_id=None)
        self.assertEqual(error.exception.status_code, 400)
        self.db.commit.assert_not_called()

    def test_missing_group_rejected(self):
        self.db.query.return_value.filter.return_value.first.return_value = None
        with self.assertRaises(HTTPException) as error:
            self.update(sector_id=999)
        self.assertEqual(error.exception.status_code, 404)
        self.db.commit.assert_not_called()

    def test_duplicate_username_rejected(self):
        with self.assertRaises(HTTPException) as error:
            self.update(username="other")
        self.assertEqual(error.exception.status_code, 400)
        self.assertEqual(self.user.username, "original")
        self.db.commit.assert_not_called()

    def test_admin_cannot_demote_self(self):
        self.admin = self.user
        self.user.role = Role.ADMIN
        with self.assertRaises(HTTPException) as error:
            self.update(role=Role.CHIEF)
        self.assertEqual(error.exception.status_code, 400)
        self.db.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
