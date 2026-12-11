import unittest
from unittest.mock import patch
from user_roles import VerifiedIdentity, bootstrap_role, can_assign_role, can_manage_guidance, ROLES

class RolePolicyTests(unittest.TestCase):
    def test_bootstrap_requires_all_verified_fields(self):
        with patch.dict("os.environ", {"POSTERIQ_BOOTSTRAP_PROVIDER":"aad","POSTERIQ_BOOTSTRAP_SUBJECT":"owner","POSTERIQ_BOOTSTRAP_EMAIL":"owner@example.invalid"}):
            self.assertEqual(bootstrap_role(VerifiedIdentity("aad","owner","OWNER@example.invalid")), "super_administrator")
            for identity in [VerifiedIdentity("aad","other","owner@example.invalid"), VerifiedIdentity("other","owner","owner@example.invalid"), VerifiedIdentity("aad","owner","other@example.invalid")]:
                self.assertEqual(bootstrap_role(identity), "researcher")

    def test_role_matrix(self):
        for actor in ROLES:
            for current in ROLES:
                for requested in ROLES:
                    expected = current != "super_administrator" and requested != "super_administrator" and (actor == "super_administrator" or (actor == "administrator" and current in {"researcher","guidance_manager"} and requested in {"researcher","guidance_manager"}))
                    self.assertEqual(can_assign_role(actor,current,requested), expected)

    def test_guidance(self):
        for role in ROLES:
            self.assertEqual(can_manage_guidance(role), role != "researcher")
        self.assertFalse(can_manage_guidance(None))
        self.assertFalse(can_assign_role(None,"researcher","administrator"))
