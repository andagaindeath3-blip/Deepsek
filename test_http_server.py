import unittest
from unittest.mock import patch

import http_server


class ToolResultTests(unittest.TestCase):
    @patch("http_server.run_cli", return_value=(0, "enrolled", ""))
    def test_setup_success(self, run_cli):
        result = http_server.tool_result("deepseek_free_setup", {})
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"][0]["text"], "enrolled")

    @patch("http_server.run_cli", return_value=(1, "", "gateway unavailable"))
    def test_setup_failure_is_reported(self, run_cli):
        result = http_server.tool_result("deepseek_free_setup", {})
        self.assertTrue(result["isError"])
        self.assertIn("gateway unavailable", result["content"][0]["text"])

    @patch("http_server.run_cli", return_value=(1, "", "not enrolled"))
    def test_status_failure_is_reported(self, run_cli):
        result = http_server.tool_result("deepseek_free_status", {})
        self.assertTrue(result["isError"])
        self.assertIn("Could not read free-tier status", result["content"][0]["text"])

    @patch("http_server.run_cli", return_value=(0, "answer", ""))
    def test_chat_success(self, run_cli):
        result = http_server.tool_result("deepseek_chat", {"prompt": "hello"})
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"][0]["text"], "answer")

    @patch("http_server.run_cli")
    def test_chat_rejects_unknown_arguments(self, run_cli):
        result = http_server.tool_result("deepseek_chat", {"prompt": "hello", "api_key": "secret"})
        self.assertTrue(result["isError"])
        run_cli.assert_not_called()

    @patch("http_server.run_cli")
    def test_chat_rejects_empty_prompt(self, run_cli):
        result = http_server.tool_result("deepseek_chat", {"prompt": "  "})
        self.assertTrue(result["isError"])
        run_cli.assert_not_called()

    def test_unknown_tool_is_error(self):
        result = http_server.tool_result("not_a_tool", {})
        self.assertTrue(result["isError"])


if __name__ == "__main__":
    unittest.main()
