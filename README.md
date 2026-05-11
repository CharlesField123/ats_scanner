# ATS Scanner — AI-Powered Resume Optimizer

An intelligent, multi-agent system that analyzes your resume against any job description, scores it for ATS compatibility, and iteratively rewrites it to maximize your chances of getting past automated screening.

Built for **IS 219 – Final Project** at NJIT, Spring 2026.

---

## What Skill This Demonstrates

**AI Agent Orchestration** — a skill consistently missing from entry-level resumes but expected in Applied AI / AI Forward Engineer roles.

This project implements a two-agent feedback loop (Auditor → Rewriter → Auditor…) using the Claude API, mirroring the multi-agent design patterns used in production AI systems. It directly addresses the gap identified when comparing my resume to real job descriptions for AI Product Engineer and Applied AI Engineer roles.

---

## How It Works

```
Resume (PDF or TXT) + Job Description
           │
           ▼
   ┌───────────────────┐
   │   Auditor Agent   │  ← scores resume, finds missing keywords
   └────────┬──────────┘
            │  score < 95?
            ▼
   ┌───────────────────┐
   │  Rewriter Agent   │  ← rewrites resume to include missing skills
   └────────┬──────────┘
            │  loop (max 4 iterations)
            ▼
   Optimized Resume (.docx)
```

1. **Node.js server** (`server/server.js`) — Express API that orchestrates the two Claude agents
2. **Python client** (`server/optimize_resume.py`) — Sends your resume + JD to the server and saves a formatted `.docx` output

---

## Project Structure

```
ats_scanner/
├── server/
│   ├── server.js            # Express API + AI agent logic
│   ├── optimize_resume.py   # Python CLI client + .docx formatter
│   ├── package.json
│   ├── job_description.txt  # Paste your target JD here
│   └── tests/
│       └── server.test.js   # Jest unit tests (Node.js)
├── tests/
│   └── test_optimize_resume.py  # pytest unit tests (Python)
├── profile.json             # Candidate profile metadata
├── resume.md                # Resume source
├── .gitignore
└── README.md
```

---

## Prerequisites

- **Node.js** v18+ and **npm**
- **Python** 3.9+
- An **Anthropic API key** ([get one here](https://console.anthropic.com/))

---

## Setup

### 1. Clone the repository
```bash
git clone https://github.com/CharlesField123/ats_scanner.git
cd ats_scanner
```

### 2. Configure environment
```bash
cd server
cp .env.example .env   # then open .env and add your key
```

`.env` format:
```
ANTHROPIC_API_KEY=sk-ant-...
```

### 3. Install Node.js dependencies
```bash
cd server
npm install
```

### 4. Install Python dependencies
```bash
pip install requests python-docx pytest
```

---

## Running the Project

### Step 1 — Start the server
```bash
cd server
npm start
# Server running on http://localhost:3001
```

### Step 2 — Run the optimizer
```bash
cd server

# Option A: pass JD as a file
python optimize_resume.py your_resume.pdf --jd-file job_description.txt

# Option B: pass JD inline
python optimize_resume.py your_resume.pdf --jd "We need a Python engineer with AWS experience..."

# Option C: interactive paste mode
python optimize_resume.py your_resume.pdf
```

The optimized resume is saved as `<resume_stem>_optimized.docx` in the same folder.

---

## Running the Tests

### Node.js tests (Jest)
```bash
cd server
npm test
```

### Python tests (pytest)
```bash
# From the project root
pytest tests/test_optimize_resume.py -v
```

Expected output:
```
PASS  tests/server.test.js
  createPrettyOutput
    ✓ includes the resume text in output
    ✓ includes OPTIMIZATION LOG header
    ✓ renders each iteration entry
    ✓ shows PERFECT MATCH when missing keywords is empty
    ✓ shows missing keyword count when keywords exist
    ✓ handles empty history without errors
  parseAuditJson
    ✓ extracts valid JSON from clean response
    ✓ extracts JSON embedded in surrounding text
    ✓ throws when no JSON object is found
    ✓ score is a number between 0 and 100
    ✓ missing_keywords is always an array

tests/test_optimize_resume.py - 17 passed
```

---

## API Reference

### `POST /api/optimize-iterative`

| Field | Type | Description |
|-------|------|-------------|
| `resume` | File | Resume file (`.pdf` or `.txt`) |
| `jobDescription` | string | Full text of the job description |

**Response:** Plain text — optimized resume + optimization log

---

## Target Role & Skill Gap Analysis

**Target roles researched:**
- AI Product Engineer (Anthropic, Scale AI, OpenAI)
- Applied AI Engineer (enterprise and startup roles)

**Skills identified as missing from original resume:**
1. **AI Agent Orchestration** — multi-step agentic pipelines, feedback loops between AI agents
2. **LLM API integration** — direct Claude/GPT API usage beyond simple completions

**Why this project addresses those gaps:**
This project implements exactly those patterns at a small but real scale — two specialized agents coordinating over multiple iterations, with structured JSON communication between them. It demonstrates I can design and build AI systems, not just use AI tools.

---

## License

MIT
