from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from file_core import make_plan, run_copy


class FileCoreTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.source = root / 'source'
        self.destination = root / 'destination'
        self.source.mkdir()
        self.destination.mkdir()

    def test_copies_nested_file_and_preserves_existing_files(self):
        nested = self.source / '資料'
        nested.mkdir()
        (nested / '合奏.txt').write_bytes(b'score')
        (self.source / 'existing.txt').write_bytes(b'new')
        (self.destination / 'existing.txt').write_bytes(b'old')
        plan = make_plan(self.source, self.destination)
        self.assertEqual(set(plan.files), {Path('資料/合奏.txt'), Path('existing.txt')})
        result = run_copy(plan)
        self.assertEqual((result.copied, result.existing, result.errors), (1, 1, []))
        self.assertEqual((nested / '合奏.txt').read_bytes(), b'score')
        self.assertEqual((self.destination / '資料' / '合奏.txt').read_bytes(), b'score')
        self.assertEqual((self.destination / 'existing.txt').read_bytes(), b'old')

    def test_copy_does_not_leave_a_partial_file_on_a_write_error(self):
        (self.source / 'large.bin').write_bytes(b'rehearsal')

        def fail(_reader, writer):
            writer.write(b'partial')
            raise OSError('disk is full')

        with patch('file_core.shutil.copyfileobj', side_effect=fail):
            result = run_copy(make_plan(self.source, self.destination))
        self.assertEqual(result.copied, 0)
        self.assertEqual(len(result.errors), 1)
        self.assertFalse((self.destination / 'large.bin').exists())

    def test_rejects_identical_and_nested_folders(self):
        child = self.source / 'child'
        child.mkdir()
        for source, destination in ((self.source, child), (child, self.source), (self.source, self.source)):
            with self.subTest(source=source, destination=destination), self.assertRaises(ValueError):
                make_plan(source, destination)

    def test_destination_parent_conflict_is_reported(self):
        (self.source / 'folder').mkdir()
        (self.source / 'folder' / 'score.txt').write_bytes(b'score')
        (self.destination / 'folder').write_bytes(b'keep')
        result = run_copy(make_plan(self.source, self.destination))
        self.assertEqual((result.copied, result.existing, len(result.errors)), (0, 0, 1))
        self.assertEqual((self.destination / 'folder').read_bytes(), b'keep')


if __name__ == '__main__':
    unittest.main()
