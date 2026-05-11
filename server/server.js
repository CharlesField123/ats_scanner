const express = require('express');
const multer = require('multer');
const pdf = require('pdf-parse');
const Anthropic = require('@anthropic-ai/sdk');
require('dotenv').config();

const app = express();
// Configure Multer to hold file in memory
const upload = multer({ storage: multer.memoryStorage() });

// Initialize Claude
const anthropic = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });
const modelName = "claude-sonnet-4-5";

// ==========================================
// 1. HELPER: File Parser (PDF vs TXT)
// ==========================================
async function parseResumeFile(file) {
    try {
        if (file.mimetype === 'application/pdf') {
            const data = await pdf(file.buffer);
            return data.text;
        } else {
            // Assume text/plain for .txt files
            return file.buffer.toString('utf-8');
        }
    } catch (e) {
        throw new Error("Failed to parse file. Ensure it is a valid PDF or TXT file.");
    }
}

// ==========================================
// 2. AI AGENT: The Auditor (Checks Score)
// ==========================================
async function auditResume(resumeText, jobDescription) {
    const prompt = `
    ROLE: Strict ATS Scanner.
    
    JOB DESCRIPTION:
    "${jobDescription}"

    CANDIDATE RESUME:
    "${resumeText}"

    TASK:
    1. Extract every hard skill, tool, certification, and requirement from the JD.
    2. Compare against the Resume. Grade a score with the weight of hireability and human-readable
    3. Return a strict JSON object.

    OUTPUT JSON FORMAT:
    {
      "score": 85,
      "missing_keywords": ["keyword1", "keyword2"],
      "critiques": ["critique1", "critique2"]
    }
    
    IMPORTANT: You must return ONLY a strictly valid JSON object. Do NOT include markdown blocks (like \`\`\`json). Do NOT include comments in the JSON. Do NOT output any conversational text before or after the JSON.
    `;

    const result = await anthropic.messages.create({
        model: modelName,
        max_tokens: 2048,
        messages: [{ role: "user", content: prompt }]
    });
    const text = result.content[0].text;
    return parseAuditJson(text);
}

// ==========================================
// 3. AI AGENT: The Fabricator (Rewrites)
// ==========================================
async function rewriteResume(currentResume, jobDescription, missingKeywords, critiques) {
    const prompt = `
    ROLE: "God Mode" Resume Writer.
    
    TASK: 
    Rewrite the resume to include these MISSING KEYWORDS: ${JSON.stringify(missingKeywords)}
    
    CONTEXT:
    - Job Description: "${jobDescription}"
    - Current Resume: "${currentResume}"
    - Critiques: "${critiques}"

    RULES:
    1. do NOT fabricate experience. e.g. If the JD needs "Kubernetes" and the user doesn't have it, tailor a similar skill or tool to tie to Kubernetes.
    2. Maintain the original formatting structure. Dont include markdown bold formattings. 
    3. Do not output JSON. Output the full, plain text of the new resume.
    4. Make the response only 1 page long max, consolidate if needed.
    5. Tell a story, do not just keyword-pad
    6. Have specific numbers and metrics to quantify achievements
    7. use action terms instead of generic descriptions
    8. make sentences easily readable
    `;

    const result = await anthropic.messages.create({
        model: modelName,
        max_tokens: 4096,
        messages: [{ role: "user", content: prompt }]
    });
    return result.content[0].text;
}

// ==========================================
// 5. HELPER: Prettify Output for Terminal
// ==========================================
function createPrettyOutput(resumeText, history) {
    let output = "";

    // Header
    output += "\n======================================================\n";
    output += "       🌟 GOD MODE ATS OPTIMIZED RESUME 🌟\n";
    output += "======================================================\n\n";

    // The Resume Content
    output += resumeText.trim();

    // The Audit Log Separator
    output += "\n\n\n";
    output += "======================================================\n";
    output += "               📊 OPTIMIZATION LOG\n";
    output += "======================================================\n";

    // Loop through history to show the battle
    history.forEach(entry => {
        output += `\n[Iteration ${entry.iteration}] -----------------------------\n`;
        output += `   SCORE:   ${entry.score}%\n`;

        if (entry.missing && entry.missing.length > 0 || entry.critiques && entry.critiques.length > 0) {
            output += `   MISSING: ${entry.missing.length} Keywords\n`;
            // Show the first 5 missing words as examples
            const examples = entry.missing.slice(0, 5).join(", ");
            const critiques = entry.critiques.slice(0, 5).join(", ");
            output += `   EXAMPLES: ${examples}...\n`;
            output += `   CRITIQUES: ${critiques}...\n`;
        } else {
            output += `   STATUS:  ✅ PERFECT MATCH\n`;
        }
    });

    output += "\n======================================================\n";
    return output;
}

// ==========================================
// 4. MAIN API ROUTE
// ==========================================
app.post('/api/optimize-iterative', upload.single('resume'), async (req, res) => {
    try {
        console.log("--- Starting Optimization Job ---");

        // A. Validate Inputs
        if (!req.file) return res.status(400).send("Error: No resume file uploaded.");

        // B. Parse
        let currentResumeText = await parseResumeFile(req.file);
        const jobDescription = req.body.jobDescription;

        if (!jobDescription) return res.status(400).send("Error: No Job Description provided.");

        // C. The Loop
        let loopCount = 0;
        let finalScore = 0;
        let history = [];
        const MAX_LOOPS = 4;

        while (loopCount < MAX_LOOPS) {
            loopCount++;

            // Audit
            console.log(`>> Iteration ${loopCount}: Auditing...`);
            const audit = await auditResume(currentResumeText, jobDescription);

            finalScore = audit.score;
            history.push({ iteration: loopCount, score: finalScore, missing: audit.missing_keywords, critiques: audit.critiques });

            // Check Exit
            if (audit.score >= 95 || audit.missing_keywords.length === 0) {
                break;
            }

            // Rewrite
            console.log(`>> Iteration ${loopCount}: Rewriting...`);
            currentResumeText = await rewriteResume(currentResumeText, jobDescription, audit.missing_keywords, audit.critiques);
        }

        // D. Format and Send as Plain Text
        const prettyText = createPrettyOutput(currentResumeText, history);

        // Set header so terminal knows it's text
        res.setHeader('Content-Type', 'text/plain');
        res.send(prettyText);

    } catch (error) {
        console.error("Server Error:", error);
        res.status(500).send("Server Error: " + error.message);
    }
});

const PORT = 3001;
if (require.main === module) {
    app.listen(PORT, () => console.log(`God Mode ATS Server running on port ${PORT}`));
}

// ==========================================
// EXPORTS (for unit testing without a live server)
// ==========================================
function parseAuditJson(text) {
    const match = text.match(/\{[\s\S]*\}/);
    if (!match) {
        throw new Error("Could not find JSON in response: " + text);
    }
    return JSON.parse(match[0]);
}

module.exports = { createPrettyOutput, parseAuditJson };