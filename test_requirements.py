import unittest
import requirements as r


class APS(unittest.TestCase):
    def test_states_minimum(self):
        self.assertEqual(r.min_aps('Applicants need a minimum APS of 28 and must apply online.'), 28)
        self.assertEqual(r.min_aps('Admission Point Score: 30'), 30)
        self.assertEqual(r.min_aps('You must have at least 32 APS points.'), 32)

    def test_several_different_values_is_unclear(self):
        self.assertIsNone(r.min_aps('BCom needs APS 30. Engineering needs APS 36.'))

    def test_same_value_repeated_is_fine(self):
        self.assertEqual(r.min_aps('APS of 28. Remember: a minimum APS of 28 is required.'), 28)

    def test_ignores_years_percentages_and_silly_numbers(self):
        self.assertIsNone(r.min_aps('APS 2026 applications open'))
        self.assertIsNone(r.min_aps('Achieve an APS of 70%'))
        self.assertIsNone(r.min_aps('APS of 5'))
        self.assertIsNone(r.min_aps('No score is mentioned. Apply by 30 June.'))


class Provinces(unittest.TestCase):
    def test_residents(self):
        self.assertEqual(r.provinces('Open to residents of Limpopo only.'), ['Limpopo'])
        self.assertEqual(r.provinces('Applicants living in the Eastern Cape and Free State.'), ['Eastern Cape', 'Free State'])
        self.assertEqual(r.provinces('Learners from KwaZulu-Natal may apply'), ['KwaZulu-Natal'])

    def test_mention_without_residence_cue_is_ignored(self):
        self.assertEqual(r.provinces('Our head office is in Gauteng and we fund engineers.'), [])
        self.assertEqual(r.provinces('Universities in the Western Cape offer the course.'), [])

    def test_all_provinces(self):
        self.assertEqual(r.provinces('Residents of Limpopo are welcome, as are learners from all provinces.'), [])

    def test_too_many_is_unclear(self):
        self.assertEqual(r.provinces('Residents of Gauteng, Limpopo and Mpumalanga. Residents of Free State too.'), [])


class Grades(unittest.TestCase):
    def test_school_leavers_only(self):
        self.assertEqual(r.grades('Open to Grade 12 learners who want to study engineering.'), ['Grade 12', 'Matric completed'])

    def test_mixed_audiences_are_unclear(self):
        self.assertEqual(r.grades('For Grade 12 learners and undergraduate students.'), [])

    def test_nothing(self):
        self.assertEqual(r.grades('We fund study in many fields.'), [])


class Extract(unittest.TestCase):
    def test_only_found_keys(self):
        self.assertEqual(r.extract('Nothing clear here.'), {})
        out = r.extract('Grade 12 learners, residents of Limpopo, minimum APS of 26.')
        self.assertEqual(out, {'min_aps': 26, 'provinces': ['Limpopo'], 'grades': ['Grade 12', 'Matric completed']})


if __name__ == '__main__':
    unittest.main()
