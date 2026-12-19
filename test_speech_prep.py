import unittest
from speech_prep import prepare_speech

class SpeechReleaseTests(unittest.TestCase):
    def test_ai_uses_both_letter_names_in_narration(self):
        self.assertEqual(
            prepare_speech("An AI tool, AI's uses, OpenAI, and a daily update.", overrides={}),
            "An [AI](/ˌA ˈI/) tool, [AI](/ˌA ˈI/)'s uses, OpenAI, and a daily update.",
        )

    def test_speech_units(self):
        self.assertEqual(prepare_speech("32°F, 15 mph, 2.35 ERA, 52%, $2.4B, a 9-3 record.",{}),
                         "32 degrees Fahrenheit, 15 miles per hour, 2.35 E R A, 52 percent, 2.4 billion dollars, a record of 9 wins and 3 losses.")

    def test_dates_and_dollars(self):
        self.assertEqual(prepare_speech('2026-12-05 and $25.',{}),'December fifth, 2026 and 25 dollars.')

    def test_roman_numeral_titles_and_names(self):
        self.assertEqual(prepare_speech("King Charles III met Joe Milton III. Super Bowl LX; World War II; Division III.",{}),
                         "King Charles the third met Joe Milton the third. Super Bowl 60; World War 2; Division 3.")

    def test_roman_numerals_do_not_change_acronyms(self):
        self.assertEqual(prepare_speech("MI6, civil rights, I agree, IV therapy, Super Bowl IIX.",{}),
                         "MI6, civil rights, I agree, IV therapy, Super Bowl IIX.")

    def test_retirement_accounts(self):
        self.assertEqual(prepare_speech("401(k) plans and 401 (K)s.",{}),"four-oh-one K plans and four-oh-one Ks.")

    def test_game_clock(self):
        self.assertEqual(prepare_speech("11:55 remaining; 1:01 left; 0:30 to go; 2:00 remaining.",{}),
                         "11 minutes and 55 seconds remaining; 1 minute and 1 second left; 30 seconds to go; 2 minutes remaining.")
        self.assertEqual(prepare_speech("At 11:55 a.m. or 9:30 p.m.",{}),"At 11:55 A M or 9:30 P M.")

    def test_meridiem_in_sentence(self):
        self.assertEqual(prepare_speech("At 11:55 a.m. the market opens. At 4 p.m. Eastern Time, it closes.",{}),
                         "At 11:55 A M the market opens. At 4 P M Eastern Time, it closes.")
        self.assertEqual(prepare_speech("At 7 p.m. Sunday and 9 AM Monday.",{}),
                         "At 7 P M Sunday and 9 A M Monday.")
        self.assertEqual(prepare_speech("From 9am to 5pm, daily.",{}),"From 9 A M to 5 P M, daily.")

    def test_meridiem_sentence_boundaries(self):
        self.assertEqual(prepare_speech("The game begins at 7 p.m. Fans will arrive early.\nHOST2: It ends at 10 p.m.",{}),
                         "The game begins at 7 P M. Fans will arrive early.\nHOST2: It ends at 10 P M.")
        self.assertEqual(prepare_speech("At 8 a.m., the doors open; at 9 a.m. they close.",{}),
                         "At 8 A M, the doors open; at 9 A M they close.")

    def test_meridiem_unrelated_text(self):
        self.assertEqual(prepare_speech("I am ready. AM radio and PM duties. 11:55 remaining.",{}),
                         "I am ready. AM radio and PM duties. 11 minutes and 55 seconds remaining.")

    def test_team_record_not_score(self):
        self.assertEqual(prepare_speech("The 3-8 Saints and 9–3 Chiefs. A 34-17 victory.",{}),
                         "The 3 and 8 Saints and 9 and 3 Chiefs. A 34-17 victory.")

    def test_spoken_month_dates(self):
        self.assertEqual(prepare_speech("December 2, January 1, November 29 and March 31.",{}),
                         "December second, January first, November twenty-ninth and March thirty-first.")
        self.assertEqual(prepare_speech("May 2026; December 32.",{}),"May 2026; December 32.")

    def test_resume_noun_not_verb(self):
        self.assertEqual(prepare_speech("Utah had a resume featuring wins. Play will resume.",{}),
                         "Utah had a résumé featuring wins. Play will resume.")

    def test_new_dictionary_overrides(self):
        text=prepare_speech("Shough and the Los Angeles Rams. Notre Dame football has a resume. Play will resume.")
        for expected in ("[Shough](/ʃˈʌk/)","[Los Angeles](/lɔs ˈænʤələs/)","[Notre Dame](/nˈOɾəɹ dˈAm/)","[résumé](/ɹˈɛzəmˌA/)","Play will resume."):
            self.assertIn(expected,text)

    def test_override(self):
        self.assertEqual(prepare_speech("Kelce and Kelceville.",{"Kelce":{"phonemes":"kˈɛlsi"}}),
                         "[Kelce](/kˈɛlsi/) and Kelceville.")

    def test_general_news_context(self):
        self.assertEqual(prepare_speech("The Equal Rights Amendment (ERA) remains debated.",{}),
                         "The Equal Rights Amendment (E R A) remains debated.")
        self.assertEqual(prepare_speech("The ERA amendment was discussed.",{}),"The E R A amendment was discussed.")
        self.assertEqual(prepare_speech("Notre Dame cathedral reopened in Paris."),"[Notre Dame](/nˈOɾəɹ dˈAm/) cathedral reopened in Paris.")
        self.assertIn("[Notre Dame](",prepare_speech("Notre Dame football won."))
        self.assertEqual(prepare_speech("C$10 and A$20.",{}),"C$10 and A$20.")
    def test_source_unchanged(self):
        original = "The pitcher had a 2.35 ERA. Kelce."
        spoken = prepare_speech(original)
        self.assertIn("E R A", spoken)
        self.assertIn("[Kelce](", spoken)
        self.assertEqual(original,"The pitcher had a 2.35 ERA. Kelce.")

    def test_mixed_sample_single_paragraph(self):
        original = ("Notre Dame football has a strong resume. "
                    "The pitcher finished with a 2.35 ERA. "
                    "The Equal Rights Amendment, or ERA, was debated. "
                    "Notre Dame cathedral reopened in Paris.")
        spoken = prepare_speech(original)
        self.assertIn("[Notre Dame](/nˈOɾəɹ dˈAm/) football", spoken)
        self.assertIn("2.35 E R A.", spoken)
        self.assertIn("or E R A, was debated.", spoken)
        self.assertIn("[Notre Dame](/nˈOɾəɹ dˈAm/) cathedral reopened in Paris.", spoken)
        self.assertEqual(spoken.count("[Notre Dame]("), 2)
        self.assertEqual(spoken.count("E R A"), 2)
        self.assertNotIn("earned run average", spoken)

    def test_american_notre_dame_all_contexts(self):
        for name in ("Notre Dame", "Notre-Dame", "Notre‑Dame", "Notre–Dame"):
            with self.subTest(name=name):
                self.assertEqual(prepare_speech(name + " reopened."), "[" + name + "](/nˈOɾəɹ dˈAm/) reopened.")

if __name__=="__main__":
    unittest.main()
