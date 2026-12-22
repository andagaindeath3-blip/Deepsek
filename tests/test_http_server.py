import unittest
from unittest.mock import patch

import http_server


class ToolResultTests(unittest.TestCase):
    @patch("http_server.run_cli", return_value=(0, "enrolled", ""))
    def test_setup_success(self, run_cli):
        result = http_server.tool_result("deepseek_free_setup", {})
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"][0]["text"], "enrolled")
        run_cli.assert_called_once_with(["free"], 120)

    @patch("http_server.run_cli", return_value=(2, "", "gateway unavailable"))
    def test_setup_failure_is_error(self, run_cli):
        result = http_server.tool_result("deepseek_free_setup", {})
        self.assertTrue(result["isError"])
        self.assertIn("gateway unavailable", result["content"][0]["text"])

    @patch("http_server.run_cli", return_value=(0, '{"remaining": 5}', ""))
    def test_status_success(self, run_cli):
        result = http_server.tool_result("deepseek_free_status", {})
        self.assertFalse(result["isError"])
        self.assertIn('"remaining": 5', result["content"][0]["text"])

    @patch("http_server.run_cli", return_value=(1, "", "not enrolled"))
    def test_status_failure_is_error(self, run_cli):
        result = http_server.tool_result("deepseek_free_status", {})
        self.assertTrue(result["isError"])
        self.assertIn("Could not read free-tier status", result["content"][0]["text"])

    @patch("http_server.run_cli", return_value=(0, "answer", ""))
    def test_chat_success(self, run_cli):
        result = http_server.tool_result("deepseek_chat", {"prompt": "hello"})
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"][0]["text"], "answer")
        self.assertEqual(run_cli.call_args.args[0][0:2], ["chat", "hello"])

    @patch("http_server.run_cli", return_value=(9, "", "request failed"))
    def test_chat_cli_failure_is_error(self, run_cli):
        result = http_server.tool_result("deepseek_chat", {"prompt": "hello"})
        self.assertTrue(result["isError"])
        self.assertIn("request failed", result["content"][0]["text"])

    def test_rejects_non_object_and_unknown_tool(self):
        self.assertTrue(http_server.tool_result("deepseek_chat", [])["isError"])
        self.assertTrue(http_server.tool_result("unknown_tool", {})["isError"])

    def test_rejects_extra_and_invalid_arguments(self):
        extra = http_server.tool_result("deepseek_free_setup", {"unexpected": True})
        invalid = http_server.tool_result("deepseek_chat", {"prompt": "  "})
        self.assertTrue(extra["isError"])
        self.assertTrue(invalid["isError"])


if __name__ == "__main__":
    unittest.main()
