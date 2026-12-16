#!/usr/bin/env python3
import importlib.util
import io
import pathlib
import unittest
import zipfile

spec = importlib.util.spec_from_file_location('build_census_household_rank', pathlib.Path(__file__).with_name('build_census_household_rank.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def fixture_zip(rows, header='TYPEHUGQ,HINCP,WGTP,ADJINC'):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('housing_fixture.csv', header + '\n' + ''.join(','.join(map(str, r)) + '\n' for r in rows))
    return output.getvalue()


class TestCensusHouseholdPums(unittest.TestCase):
    def test_filters_group_quarters_vacant_nonpositive_and_adjusts(self):
        rows = [(1, 100000, 10, 1000000),   # kept
                (2, 500000, 10, 1000000),   # group quarters
                (1, '', 10, 1000000),       # vacant: blank income
                (1, 0, 10, 1000000),        # zero income
                (1, -5000, 10, 1000000),    # negative income
                (1, 50000, 0, 1000000),     # zero weight
                (1, 80000, 3, 1100000)]     # inflation-adjusted
        self.assertEqual(list(module.archive_rows(fixture_zip(rows), 'AZ')), [(100000, 10), (88000, 3)])

    def test_missing_columns_rejected(self):
        with self.assertRaises(ValueError):
            list(module.archive_rows(fixture_zip([(1, 100, 1)], header='TYPEHUGQ,HINCP,WGTP'), 'AZ'))

    def test_no_eligible_households_rejected(self):
        with self.assertRaises(ValueError):
            list(module.archive_rows(fixture_zip([(2, 100000, 5, 1000000)]), 'AZ'))

    def test_weighted_percentiles_shared_with_person_builder(self):
        values = module.weighted_percentiles([(50000, 1), (90000, 1), (150000, 98)])
        self.assertEqual(values[49], 150000)
        self.assertEqual(len(values), 99)


if __name__ == '__main__':
    unittest.main()
