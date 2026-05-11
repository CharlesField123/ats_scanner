import os
import json
import subprocess
from pathlib import Path

def generate_resumes():
    input_file = "validated_jobs.json"
    if not os.path.exists(input_file):
        print(f"File {input_file} not found.")
        return

    with open(input_file, "r") as f:
        jobs = json.load(f)

    base_resume = "server/resume.txt" # We will use the text version, or resume.docx
    if not os.path.exists(base_resume):
        base_resume = "server/resume.docx"
        if not os.path.exists(base_resume):
             print(f"Base resume not found at {base_resume}")
             return
             
    output_dir = Path("optimized_resumes")
    output_dir.mkdir(exist_ok=True)

    print(f"Generating optimized resumes for {len(jobs)} jobs...")
    
    for idx, job in enumerate(jobs):
        company = job.get("company", "Unknown")
        title = job.get("title", "Unknown")
        jd = job.get("job_description", "")
        link = job.get("application_link", "")
        
        if not jd or not link:
            print(f"  [-] Skipping {company} - {title} (no JD or invalid link)")
            continue

        safe_company = "".join(c for c in company if c.isalnum() or c in (" ", "-", "_")).strip()
        safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "-", "_")).strip()
        
        output_path = output_dir / f"{safe_company}_{safe_title}_resume.docx"
        job["resume_path"] = str(output_path.resolve())

        if output_path.exists():
            print(f"\n[{idx+1}/{len(jobs)}] Resume already exists for {company} - {title}. Skipping generation.")
            continue

        print(f"\n[{idx+1}/{len(jobs)}] Optimizing resume for: {company} - {title}")
        
        # Write JD to a temporary file
        temp_jd_path = "temp_jd.txt"
        with open(temp_jd_path, "w", encoding="utf-8") as f:
            f.write(jd)

        # Call the existing optimize_resume.py
        try:
            cmd = [
                "python", 
                "server/optimize_resume.py", 
                base_resume, 
                "--jd-file", 
                temp_jd_path, 
                "--output", 
                str(output_path)
            ]
            subprocess.run(cmd, check=True)
            print(f"  [+] Saved optimized resume to {output_path}")
        except subprocess.CalledProcessError as e:
            print(f"  [-] Failed to optimize resume: {e}")
        finally:
            if os.path.exists(temp_jd_path):
                os.remove(temp_jd_path)

    # Update validated_jobs.json with the resume paths
    with open(input_file, "w") as f:
        json.dump(jobs, f, indent=2)
    print(f"\n[+] Updated {input_file} with resume paths.")

if __name__ == "__main__":
    # Ensure server is running before this script executes!
    generate_resumes()
