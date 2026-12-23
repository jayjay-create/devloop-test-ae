import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).parent
USAGE = "Aufruf: python3 -m unsergeld ORDNER [--port N]\n"


def run_program(*arguments):
    return subprocess.run(  # noqa: S603 - our own program
        [sys.executable, "-B", "-m", "unsergeld", *arguments],
        capture_output=True,
        check=False,
        encoding="utf-8",
        timeout=60,
        cwd=PROJECT,
    )


class CommandTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = temporary.name

    def assert_ends(self, run, message, code):
        self.assertEqual((run.stderr, run.stdout, run.returncode), (message, "", code))

    def test_it_prints_the_url_and_serves_on_it(self):
        process = subprocess.Popen(  # noqa: S603 - our own program
            [sys.executable, "-B", "-m", "unsergeld", self.folder, "--port", "0"],
            stdout=subprocess.PIPE,
            encoding="utf-8",
            cwd=PROJECT,
        )
        self.addCleanup(process.communicate)
        self.addCleanup(process.terminate)

        url = process.stdout.readline().strip()

        self.assertRegex(url, r"^http://127\.0\.0\.1:[1-9][0-9]*/$")
        with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310 - the address it printed
            self.assertIn("Unser Geld", response.read().decode("utf-8"))

    def test_a_folder_that_does_not_exist_ends_with_a_message(self):
        missing = str(Path(self.folder, "fehlt"))

        run = run_program(missing, "--port", "0")

        self.assert_ends(run, f"Ordner kann nicht gelesen werden: {missing}\n", 1)

    def test_an_empty_folder_name_ends_with_a_message(self):
        run = run_program("", "--port", "0")

        self.assert_ends(run, "Ordner kann nicht gelesen werden: \n", 1)

    def test_a_file_as_folder_ends_with_a_message(self):
        path = Path(self.folder, "a.csv")
        path.write_text("x", encoding="utf-8")

        run = run_program(str(path), "--port", "0")

        self.assert_ends(run, f"Ordner kann nicht gelesen werden: {path}\n", 1)

    def test_a_port_in_use_ends_with_a_message(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            port = taken.getsockname()[1]

            run = run_program(self.folder, "--port", str(port))

        self.assert_ends(run, f"Port {port} ist bereits belegt.\n", 1)

    def test_wrong_arguments_print_the_usage_in_german(self):
        for arguments in (
            (),
            (self.folder, self.folder),
            (self.folder, "--port"),
            (self.folder, "--port", "x"),
            (self.folder, "--port", "65536"),
            (self.folder, "--port", "-1"),
            (self.folder, "--prot", "1"),
            ("--help",),
        ):
            with self.subTest(arguments=arguments):
                self.assert_ends(run_program(*arguments), USAGE, 2)


if __name__ == "__main__":
    unittest.main()
