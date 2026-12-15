"""Offline tests for country_profiles (no network). Run:  python -m unittest tests.test_country_profiles   or   python tests/test_country_profiles.py"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import country_profiles as C


class ProfileFor(unittest.TestCase):
    def test_regions(self):
        cases = {"India": "india", "united states": "us", "USA": "us", "US": "us", "United Kingdom": "uk", "UK": "uk", "England": "uk",
                 "Ireland": "ireland", "Canada": "canada", "Germany": "dach", "Austria": "dach", "Switzerland": "dach",
                 "Netherlands": "netherlands", "France": "france", "Sweden": "nordics", "Denmark": "nordics", "Norway": "nordics",
                 "Finland": "nordics", "UAE": "gulf", "United Arab Emirates": "gulf", "Saudi Arabia": "gulf", "Qatar": "gulf",
                 "Singapore": "singapore", "Australia": "anz", "New Zealand": "anz", "Japan": "japan"}
        for country, region in cases.items():
            self.assertEqual(C.profile_for(country)["region"], region, country)

    def test_defaults(self):
        for c in ("", None, "Remote", "remote", "Atlantis", "Hong Kong", "  "):
            self.assertEqual(C.profile_for(c)["region"], "india", repr(c))

    def test_remote_prefix(self):
        self.assertEqual(C.profile_for("Remote - United States")["region"], "us")
        self.assertEqual(C.profile_for("Remote (Germany)")["region"], "dach")

    def test_every_profile_complete(self):
        for rid, p in C.PROFILES.items():
            self.assertEqual(p["region"], rid)
            self.assertIn(p["spelling"], ("US", "UK"))
            self.assertTrue(3 <= len(p["resume_notes"]) <= 6, rid)
            self.assertTrue(3 <= len(p["email_tone"]) <= 6, rid)
            self.assertTrue(p["followup_days"] and all(isinstance(d, int) and d > 0 for d in p["followup_days"]), rid)
            self.assertTrue(p["values"], rid)

    def test_no_invented_claims_in_notes(self):
        """Any mention of a photo / personal detail must be a prohibition, and no note may claim eligibility or citizenship."""
        import re
        for rid, p in C.PROFILES.items():
            for line in p["resume_notes"] + p["email_tone"]:
                low = line.lower()
                if re.search(r"photo|date of birth|nationality|marital", low):
                    self.assertRegex(low, r"\b(never|not|no)\b", f"{rid}: {line}")
                self.assertNotRegex(low, r"citizen|eligible for|work permit holder|i hold a", f"{rid}: {line}")

    def test_sponsorship_wording_is_truthful(self):
        for rid, p in C.PROFILES.items():
            if rid == "india":
                continue
            self.assertIn("would need visa sponsorship", " ".join(p["email_tone"]), rid)

    def test_prompt_blocks(self):
        r, e = C.resume_prompt_block("United Kingdom"), C.email_prompt_block("Germany")
        self.assertIn("British", r); self.assertIn("one page", r); self.assertIn("never add a photo", r)
        self.assertIn("Dear Ms", e); self.assertIn("formal", e.lower())
        self.assertIn("American", C.resume_prompt_block("USA"))
        self.assertIn("INDIA", C.resume_prompt_block(""))


class Spelling(unittest.TestCase):
    def test_us_to_uk(self):
        self.assertEqual(C.apply_spelling("Monetization and Pricing Optimization", "UK"), "Monetisation and Pricing Optimisation")
        self.assertEqual(C.apply_spelling("prioritization of personalized offers; analyzed behavior at the center", "UK"),
                         "prioritisation of personalised offers; analysed behaviour at the centre")
        self.assertEqual(C.apply_spelling("We organize and optimize.", "UK"), "We organise and optimise.")

    def test_uk_to_us(self):
        self.assertEqual(C.apply_spelling("Monetisation, optimisation, analysed behaviour at the centre", "US"),
                         "Monetization, optimization, analyzed behavior at the center")
        self.assertEqual(C.apply_spelling("a loyalty programme", "US"), "a loyalty program")

    def test_acronyms_urls_emails_untouched(self):
        self.assertEqual(C.apply_spelling("ORGANIZATION and CRO", "UK"), "ORGANIZATION and CRO")
        t = "see https://center.example.com or mail a@center.com"
        self.assertEqual(C.apply_spelling(t, "UK"), t)

    def test_protected_names(self):
        self.assertEqual(C.apply_spelling("Google Analytics Center", "UK", protect=("Google Analytics Center",)), "Google Analytics Center")
        self.assertEqual(C.apply_spelling("Data Center and Optimization", "UK", protect=("Data Center",)), "Data Center and Optimisation")

    def test_program_only_where_safe(self):
        self.assertEqual(C.apply_spelling("a loyalty program for partners", "UK"), "a loyalty programme for partners")
        self.assertEqual(C.apply_spelling("Python programming and program manager", "UK"), "Python programming and program manager")
        self.assertEqual(C.apply_spelling("a program that runs nightly", "UK"), "a program that runs nightly")

    def test_case_preserved_and_idempotent(self):
        self.assertEqual(C.apply_spelling("Optimization first. optimization later.", "UK"), "Optimisation first. optimisation later.")
        once = C.apply_spelling("Monetization and behavior", "UK")
        self.assertEqual(C.apply_spelling(once, "UK"), once)

    def test_words_that_keep_z(self):
        self.assertEqual(C.apply_spelling("size prize seize capsize", "UK"), "size prize seize capsize")

    def test_bad_target_is_noop(self):
        self.assertEqual(C.apply_spelling("Monetization", "FR"), "Monetization")
        self.assertEqual(C.apply_spelling("", "UK"), "")

    def test_resume_text_round_trip(self):
        resume = "Pricing strategy: Dynamic pricing (+10% margin); LTV-cohort offers; hyper-personalised retargeting; Funnel Optimization"
        uk = C.apply_spelling(resume, "UK")
        self.assertIn("Optimisation", uk); self.assertIn("+10%", uk); self.assertIn("LTV-cohort", uk)


if __name__ == "__main__":
    unittest.main(verbosity=2)
