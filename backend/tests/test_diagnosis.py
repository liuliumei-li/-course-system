from unittest import TestCase, main
from unittest.mock import Mock, patch

from fastapi import HTTPException
from pydantic import ValidationError

from app.api.routes.learning import Advice, InvalidOutput, diagnose


class DiagnosisTest(TestCase):
    def test_extra_suggestions(self):
        report = Advice.model_validate_json('{"observation":"ok","steps":["a","b","c","d","e"]}')
        self.assertEqual(report.steps, ["a", "b", "c", "d"])

    def test_invalid_suggestions(self):
        for steps in ([], [" "], "text", [None]):
            with self.assertRaises(ValidationError):
                Advice(observation="ok", steps=steps)

    @patch("app.api.routes.learning._request")
    def test_retry_only_bad_output(self, request):
        data = {"overall": {"count": 5}, "topics": [], "errors": []}
        report = Advice(observation="ok", steps=["review"])
        request.side_effect = [InvalidOutput("invalid"), report]
        self.assertEqual(diagnose(Mock(), data=data), report)
        self.assertEqual(request.call_count, 2)
        request.reset_mock()
        request.side_effect = HTTPException(503)
        with self.assertRaises(HTTPException):
            diagnose(Mock(), data=data)
        request.assert_called_once()


if __name__ == "__main__":
    main()
