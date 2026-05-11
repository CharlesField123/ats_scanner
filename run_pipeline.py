import subprocess
import sys
import time

def run_script(script_name, *args):
    print(f"\n{'='*60}")
    print(f"🚀 Running Step: {script_name}")
    print(f"{'='*60}")
    
    cmd = [sys.executable, script_name] + list(args)
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as e:
        print(f"\n❌ Error executing {script_name}: {e}")
        sys.exit(1)
        
def main():
    print("Starting Runway Auto-Apply Pipeline...")
    
    # Step 1: Scrape Runway for Jobs
    # Note: runwayjobscraper.py might take args. Let's run it default to get the latest json.
    # It outputs runway_remote_jobs.json
    run_script("runwayjobscraper.py", "--output", "runway_remote_jobs.json")
    
    # Step 2: Find Direct Links and Validate via Serper/Groq
    run_script("2_link_finder_and_validator.py")
    
    # Step 3: Generate Optimized Resumes
    # NOTE: The local Node server (server.js) MUST be running for this step to work.
    print("\n[NOTE] Step 3 requires the Node server at server/server.js to be running.")
    print("If it's not running, this step will fail.")
    time.sleep(2)
    run_script("3_resume_generator.py")
    
    # Step 4: Auto Apply with Groq Agent
    run_script("4_groq_auto_apply.py")
    
    print("\n✅ Pipeline completed successfully.")

if __name__ == "__main__":
    main()
