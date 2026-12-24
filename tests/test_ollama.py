"""The local model client, against a small stand-in for the Ollama server."""
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lcf.config import Settings, allowed, model_folder  # noqa: E402
from lcf.llm import LLMError, OllamaClient  # noqa: E402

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

    def test_the_key_goes_only_to_ollamas_own_address(self):
        with mock.patch.dict(os.environ, {"OLLAMA_API_KEY": "secret"}):
            self.assertEqual(OllamaClient(self.client.settings).headers, {})
            cloud = OllamaClient(Settings("ollama", "m", None, 4096, "https://ollama.com"))
            self.assertEqual(cloud.headers, {"Authorization": "Bearer secret"})
            with mock.patch("lcf.llm.post_json", return_value={"message": {
                    "content": "", "tool_calls": [{"function": {
                        "name": "finding", "arguments": {"date": "x"}}}]}}) as sent:
                cloud.generate("Answer.", [{"role": "user", "text": "?"}], [TOOL], "finding", 5)
            self.assertEqual(sent.call_args.args[0], "https://ollama.com/api/chat")
            self.assertEqual(len(sent.call_args.args[1]["tools"]), 1)
        with mock.patch.dict(os.environ, {"OLLAMA_API_KEY": ""}):
            with self.assertRaisesRegex(LLMError, "OLLAMA_API_KEY"):
                OllamaClient(Settings("ollama", "m", None, 4096, "https://ollama.com"))

    def test_local_models_get_longer_and_a_folder_windows_accepts(self):
        with mock.patch.dict(os.environ, {"LCF_PROVIDER": "ollama"}):
            self.assertEqual(allowed(60), 600)
        with mock.patch.dict(os.environ, {"LCF_PROVIDER": "gemini"}):
            self.assertEqual(allowed(60), 60)
        self.assertEqual(model_folder("qwen3.5:4b"), "qwen3.5_4b")
        self.assertEqual(model_folder("gemini-3.5-flash-lite"), "gemini-3.5-flash-lite")


if __name__ == "__main__":
    unittest.main()
