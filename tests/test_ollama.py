"""The local model client, against a small stand-in for the Ollama server."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import free_model  # noqa: E402
from lcf.config import Settings, allowed, model_folder  # noqa: E402
from lcf.llm import GroqClient, LLMError, NvidiaClient, OllamaClient, make_client  # noqa: E402

TOOL = {"name": "finding", "description": "One finding.", "parameters": {
    "type": "object", "properties": {"date": {"type": "string"}}, "required": ["date"]}}


class Ollama(unittest.TestCase):
    def setUp(self):
        test = self
        self.asked, self.answers = [], []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                test.asked.append(json.loads(body))
                status, answer = test.answers.pop(0)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(answer).encode())

            def log_message(self, *_):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = OllamaClient(Settings("ollama", "small:4b", None, 4096,
                                            f"http://127.0.0.1:{self.server.server_port}"))

    def ask(self, text="When was it paid?", force="finding"):
        return self.client.generate("Answer.", [{"role": "user", "text": text}], [TOOL], force, 10)

    def says(self, content, **more):
        self.answers.append((200, {"message": {"content": content, **more},
                                   "prompt_eval_count": 7, "eval_count": 3}))

    def test_a_forced_tool_is_answered_in_its_own_form(self):
        self.says('{"date": "4 May"}')
        reply = self.ask()
        self.assertEqual([(c["name"], c["args"]) for c in reply.tool_calls],
                         [("finding", {"date": "4 May"})])
        self.assertEqual(self.asked[0]["format"], TOOL["parameters"])
        self.assertIs(self.asked[0]["think"], False)
        self.assertEqual((reply.input_tokens, reply.output_tokens), (7, 3))

    def test_an_answer_in_the_wrong_form_can_be_tried_again(self):
        self.says("I think it was in May")
        with self.assertRaises(LLMError) as caught:
            self.ask()
        self.assertTrue(caught.exception.retry)

    def test_a_free_choice_of_tools_is_offered_normally(self):
        self.says("", tool_calls=[{"function": {"name": "finding", "arguments": {"date": "x"}}}])
        self.assertEqual(self.ask(force=None).tool_calls[0]["args"], {"date": "x"})
        self.assertIn("tools", self.asked[0])
        self.assertNotIn("format", self.asked[0])

    def test_a_prompt_that_would_be_cut_is_refused(self):
        with self.assertRaisesRegex(LLMError, "LCF_NUM_CTX"):
            self.ask("word " * 4000)
        self.assertEqual(self.asked, [])

    def test_a_missing_model_says_what_to_run(self):
        self.answers.append((404, {"error": "model not found"}))
        with self.assertRaisesRegex(LLMError, "ollama pull small:4b"):
            self.ask()

    def test_a_model_without_thinking_is_asked_again_without_it(self):
        self.answers.append((400, {"error": "small:4b does not support thinking"}))
        self.says('{"date": "4 May"}')
        self.assertTrue(self.ask().tool_calls)
        self.assertNotIn("think", self.asked[1])

    def test_local_models_get_longer_and_a_folder_windows_accepts(self):
        with mock.patch.dict(os.environ, {"LCF_PROVIDER": "ollama"}):
            self.assertEqual(allowed(60), 600)
        with mock.patch.dict(os.environ, {"LCF_PROVIDER": "gemini"}):
            self.assertEqual(allowed(60), 60)
        self.assertEqual(model_folder("qwen3.5:4b"), "qwen3.5_4b")
        self.assertEqual(model_folder("gemini-3.5-flash-lite"), "gemini-3.5-flash-lite")


class Groq(unittest.TestCase):
    def test_a_garbled_answer_is_asked_for_again(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "test"}):
            client = GroqClient(Settings("groq", "m", None, 16384, ""))
        for code in ("tool_use_failed", "output_parse_failed"):
            with mock.patch("lcf.llm.post_json",
                            side_effect=LLMError('HTTP 400: {"code":"%s"}' % code)):
                with self.assertRaises(LLMError) as caught:
                    client.generate("s", [], [], None, 5)
            self.assertTrue(caught.exception.retry)


    def test_a_cut_off_answer_is_an_error_not_an_empty_answer(self):
        with mock.patch.dict(os.environ, {"NVIDIA_API_KEY": "nv"}):
            client = make_client(Settings("nvidia", "m", None, 16384, ""))
        half = {"choices": [{"finish_reason": "length", "message": {"tool_calls": [
            {"id": "1", "function": {"name": "a", "arguments": '{"claims": ['}}]}}]}
        with mock.patch("lcf.llm.post_json", return_value=half):
            with self.assertRaises(LLMError) as caught:
                client.generate("s", [], [], "a", 5)
        self.assertTrue(caught.exception.retry)

    def test_nvidia_uses_its_own_address_and_key(self):
        answer = {"choices": [{"message": {"tool_calls": [
            {"id": "1", "function": {"name": "a", "arguments": "{}"}}]}}]}
        with mock.patch.dict(os.environ, {"NVIDIA_API_KEY": "nv"}):
            client = make_client(Settings("nvidia", "m", None, 16384, ""))
        with mock.patch("lcf.llm.post_json", return_value=answer) as sent:
            self.assertEqual(client.generate("s", [], [], "a", 5).tool_calls[0]["name"], "a")
        self.assertIsInstance(client, NvidiaClient)
        self.assertIn("integrate.api.nvidia.com", sent.call_args[0][0])
        self.assertEqual(sent.call_args[0][2]["Authorization"], "Bearer nv")
        self.assertEqual(sent.call_args[0][3], 5)  # the run's own limit is nearer
        with mock.patch("lcf.llm.post_json", return_value=answer) as sent:
            client.generate("s", [], [], "a", 600)
        self.assertEqual(sent.call_args[0][3], 120)  # one hung request does not use up the run


class Setup(unittest.TestCase):
    def test_only_the_model_lines_of_the_env_file_change(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text("LCF_PROVIDER=gemini\nGEMINI_API_KEY=k1\n# note\nLCF_MODEL=old\n"
                            "OLLAMA_URL=https://ollama.com\nLCF_API_TOKEN=a=b\n", encoding="utf-8")
            free_model.write_env(path, "ollama", "qwen3.5:4b")
            self.assertEqual(path.read_text(encoding="utf-8").splitlines(), [
                "LCF_PROVIDER=ollama", "LCF_MODEL=qwen3.5:4b", "GEMINI_API_KEY=k1", "# note",
                "LCF_API_TOKEN=a=b"])
            free_model.write_env(path, "gemini", "gemini-3.5-flash-lite")
            self.assertIn("GEMINI_API_KEY=k1", path.read_text(encoding="utf-8"))

    def test_nothing_changes_when_ollama_is_not_running(self):
        with mock.patch.object(free_model, "installed_models", return_value=None), \
                mock.patch.object(free_model, "write_env") as written:
            with self.assertRaisesRegex(SystemExit, "Nothing was changed"):
                free_model.main(["local"])
            written.assert_not_called()


if __name__ == "__main__":
    unittest.main()
