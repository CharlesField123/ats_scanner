import asyncio
import os
import json
from dotenv import load_dotenv
from browser_use import Agent, ChatAnthropic, Controller, BrowserSession

load_dotenv(dotenv_path="server/.env")
load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
if not ANTHROPIC_API_KEY:
    print("Warning: ANTHROPIC_API_KEY not found in .env")

llm = ChatAnthropic(
    model="claude-sonnet-4-5",
    temperature=0,
)

def load_profile() -> dict:
    profile_path = "profile.json"
    if not os.path.exists(profile_path):
        print("Warning: profile.json not found. Using empty profile.")
        return {}
    with open(profile_path, "r") as f:
        return json.load(f)

def build_task(job: dict, profile: dict, abs_resume_path: str) -> str:
    addr = profile.get("address", {})
    link = job.get("application_link", "")
    company = job.get("company", "")
    title = job.get("title", "")

    return f"""
You are an automated job application agent.
Your goal: navigate to the application URL for "{title}" at "{company}" and submit the form.

URL: {link}

--- PERSONAL INFORMATION ---
First Name:   {profile.get("first_name", "")}
Last Name:    {profile.get("last_name", "")}
Full Name:    {profile.get("full_name", "")}
Email:        {profile.get("email", "")}
Phone:        {profile.get("phone", "")}
Street:       {addr.get("street", "") or "(leave blank)"}
City:         {addr.get("city", "")}
State:        {addr.get("state", "")}
Zip Code:     {addr.get("zip", "")}
Country:      {addr.get("country", "United States")}
LinkedIn:     {profile.get("linkedin", "")}
GitHub:       {profile.get("github", "")}
Portfolio:    {profile.get("portfolio", "")}
University:   {profile.get("university", "")}
Degree:       {profile.get("degree", "")}
Grad Year:    {profile.get("graduation_year", "")}
GPA:          {profile.get("gpa") or "(leave blank)"}
Skills:       {", ".join(profile.get("skills", []))}

--- STANDARD ANSWERS ---
Work Authorization: {profile.get("work_authorization", "Authorized to work in the US")}
Requires Sponsorship: {"No" if not profile.get("requires_sponsorship", False) else "Yes"}
Disability Status: {profile.get("disability_status", "Decline to answer")}
Veteran Status:    {profile.get("veteran_status", "Decline to answer")}
Gender:            {profile.get("gender", "Decline to answer")}
Ethnicity:         {profile.get("ethnicity", "Decline to answer")}

Cover Letter (if requested):
{profile.get("cover_letter_intro", "")}

--- RESUME UPLOAD ---
The resume file path is: {abs_resume_path}
IMPORTANT: To upload the resume, call the custom action "upload_resume" with the file path above.
DO NOT try to open a file picker dialog or click a file upload button manually.
After calling upload_resume, verify the filename appears on the page before proceeding.

--- STEP-BY-STEP INSTRUCTIONS ---
1. Navigate to the URL above.
2. If shown a job description page, find and click "Apply" or "Apply Now".
3. Fill in all text fields, dropdowns, and checkboxes using personal info above.
4. When you reach the resume/CV upload section, call the upload_resume action.
5. Answer EEO and compliance questions using the Standard Answers above.
6. Click the final Submit button.
7. Confirm the success confirmation page loads, then stop.
"""

async def apply_to_job(job: dict, profile: dict):
    link = job.get("application_link")
    resume_path = job.get("resume_path")
    company = job.get("company")

    if not link:
        print(f"Skipping {company} - no valid application link.")
        return

    if not resume_path or not os.path.exists(resume_path):
        print(f"Skipping {company} - resume not found at {resume_path}.")
        return

    abs_resume_path = os.path.abspath(resume_path)
    print(f"\n[*] Starting Agent for {company} at {link}")
    print(f"    Resume: {abs_resume_path}")

    task = build_task(job, profile, abs_resume_path)

    # ── Custom action: programmatic file upload ──────────────────────────────
    # Registers a tool the agent can call instead of clicking the OS file dialog.
    controller = Controller()

    @controller.action(
        "Upload a resume file to the page's file input element. "
        "Use this whenever you need to upload a resume or CV.",
    )
    async def upload_resume(file_path: str, browser: BrowserSession):
        page = await browser.get_current_page()

        # Try common file input selectors in order of specificity
        selectors = [
            'input[type="file"][name*="resume"]',
            'input[type="file"][name*="cv"]',
            'input[type="file"][accept*="pdf"]',
            'input[type="file"][accept*=".doc"]',
            'input[type="file"]',  # fallback: any file input
        ]

        for selector in selectors:
            try:
                el = page.locator(selector).first
                if await el.count() > 0:
                    await el.set_input_files(file_path)
                    print(f"    [+] File uploaded via selector: {selector}")
                    return f"Resume uploaded successfully using selector '{selector}'"
            except Exception:
                continue

        return "ERROR: Could not find a file input element on the page. Try scrolling to the resume upload section first."

    # ────────────────────────────────────────────────────────────────────────

    try:
        browser_session = BrowserSession()
        agent = Agent(
            task=task,
            llm=llm,
            browser_session=browser_session,
            controller=controller,
            available_file_paths=[abs_resume_path],
        )

        result = await agent.run()
        print(f"  [+] Agent finished for {company}")
        print(result)

    except Exception as e:
        print(f"  [-] Agent error on {company}: {e}")

async def main():
    input_file = "validated_jobs.json"
    if not os.path.exists(input_file):
        print(f"File {input_file} not found. Run the pipeline first.")
        return

    profile = load_profile()
    if not profile.get("email"):
        print("\n⚠️  Warning: Email is empty in profile.json. Please fill it in!")

    with open(input_file, "r") as f:
        jobs = json.load(f)

    print(f"Loaded {len(jobs)} jobs for auto-application.")

    for job in jobs:
        await apply_to_job(job, profile)

    print("\n[+] All applications processed.")

if __name__ == "__main__":
    asyncio.run(main())
