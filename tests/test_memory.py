import tempfile
import unittest
from pathlib import Path

import main


class ChatMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.original_database_path = main.DATABASE_PATH
        main.DATABASE_PATH = Path(self.temporary_directory.name) / "chat.sqlite3"
        main.initialize_database()

    def tearDown(self) -> None:
        main.DATABASE_PATH = self.original_database_path
        self.temporary_directory.cleanup()

    def test_persists_messages_and_returns_recent_messages_in_order(self) -> None:
        main.save_message("user", "Browser", "First message")
        main.save_message("assistant", "Qwen", "First reply")
        main.save_message("user", "Browser", "Second message")

        main.initialize_database()
        messages = main.load_recent_messages(2)

        self.assertEqual(
            [message["content"] for message in messages],
            ["First reply", "Second message"],
        )


if __name__ == "__main__":
    unittest.main()
