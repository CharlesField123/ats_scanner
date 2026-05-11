"""
test_optimize_resume.py
Unit tests for optimize_resume.py helper functions.
Run with: pytest tests/test_optimize_resume.py -v
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))

import pytest
from optimize_resume import (
    is_main_header,
    is_sub_header,
    is_contact_line,
    split_server_response,
)


# ──────────────────────────────────────────────────────────────────
# is_main_header
# ──────────────────────────────────────────────────────────────────
class TestIsMainHeader:
    def test_recognises_experience(self):
        assert is_main_header("EXPERIENCE") is True

    def test_recognises_education(self):
        assert is_main_header("EDUCATION") is True

    def test_recognises_skills(self):
        assert is_main_header("SKILLS") is True

    def test_recognises_projects(self):
        assert is_main_header("PROJECTS") is True

    def test_rejects_random_line(self):
        assert is_main_header("Developed a REST API using Node.js") is False

    def test_case_insensitive(self):
        assert is_main_header("experience") is True

    def test_strips_trailing_colon(self):
        assert is_main_header("EDUCATION:") is True


# ──────────────────────────────────────────────────────────────────
# is_sub_header
# ──────────────────────────────────────────────────────────────────
class TestIsSubHeader:
    def test_recognises_all_caps_short_line(self):
        assert is_sub_header("BACKEND") is True

    def test_primary_headers_are_excluded(self):
        # Primary headers should NOT be classified as sub-headers
        assert is_sub_header("EXPERIENCE") is False

    def test_rejects_mixed_case(self):
        assert is_sub_header("Backend Engineer") is False

    def test_rejects_line_with_digits(self):
        assert is_sub_header("PYTHON 3") is False


# ──────────────────────────────────────────────────────────────────
# is_contact_line
# ──────────────────────────────────────────────────────────────────
class TestIsContactLine:
    def test_detects_email(self):
        assert is_contact_line("charles@example.com") is True

    def test_detects_linkedin(self):
        assert is_contact_line("linkedin.com/in/charles-field") is True

    def test_detects_github(self):
        assert is_contact_line("github.com/CharlesField123") is True

    def test_detects_phone(self):
        assert is_contact_line("732-575-6253") is True

    def test_rejects_plain_text(self):
        assert is_contact_line("Built scalable microservices with Docker") is False


# ──────────────────────────────────────────────────────────────────
# split_server_response
# ──────────────────────────────────────────────────────────────────
class TestSplitServerResponse:
    SAMPLE_RESPONSE = """\
======================================================
       🌟 GOD MODE ATS OPTIMIZED RESUME 🌟
======================================================

John Doe
Software Engineer | Python | AWS

EXPERIENCE
- Built REST APIs serving 10k users daily

======================================================
               📊 OPTIMIZATION LOG
======================================================

[Iteration 1] -----------------------------
   SCORE:   85%
   MISSING: 2 Keywords

======================================================
"""

    def test_resume_text_is_extracted(self):
        resume, _ = split_server_response(self.SAMPLE_RESPONSE)
        assert "John Doe" in resume

    def test_log_is_extracted(self):
        _, log = split_server_response(self.SAMPLE_RESPONSE)
        assert "Iteration 1" in log

    def test_god_mode_header_excluded_from_resume(self):
        resume, _ = split_server_response(self.SAMPLE_RESPONSE)
        assert "GOD MODE" not in resume

    def test_empty_string_returns_empty(self):
        resume, log = split_server_response("")
        assert resume == ""
        assert log == ""

    def test_no_log_section_returns_empty_log(self):
        simple = "======\nJane Smith\nEngineer\n======"
        resume, log = split_server_response(simple)
        assert "Jane Smith" in resume
        assert log == ""
