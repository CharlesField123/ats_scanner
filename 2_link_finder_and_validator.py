import os
import json
import requests
import time
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage, HumanMessage
from pydantic import BaseModel, Field

# Load environment variables
# We look for .env in the server/ directory based on previous inspection, or current dir
load_dotenv(dotenv_path="server/.env")
load_dotenv() # also try current dir

SERPER_API_KEY = os.getenv("SERPER_API_KEY")
if not SERPER_API_KEY:
    print("Warning: SERPER_API_KEY not found in .env")

# Initialize Groq LLM
llm = ChatGroq(
    model="llama-3.1-8b-instant",
    temperature=0,
)

class LinkValidation(BaseModel):
    is_direct_apply: bool = Field(description="True if this is a direct application link (e.g. Lever, Greenhouse, Workday, or direct company page) and not a job board.")
    direct_link: str = Field(description="The valid direct application URL, or empty string if none found.")
    reason: str = Field(description="Reasoning for the selection.")

def search_job_link(company: str, title: str) -> list:
    """Use Serper to search for the application link."""
    url = "https://google.serper.dev/search"
    query = f"{company} {title} job application"
    payload = json.dumps({"q": query, "num": 5})
    headers = {
        'X-API-KEY': SERPER_API_KEY,
        'Content-Type': 'application/json'
    }
    
    try:
        response = requests.request("POST", url, headers=headers, data=payload)
        response.raise_for_status()
        return response.json().get("organic", [])
    except Exception as e:
        print(f"Error searching for {company} - {title}: {e}")
        return []

def validate_link_with_groq(company: str, title: str, search_results: list) -> str:
    """Ask Groq to pick the best direct application link from search results."""
    if not search_results:
        return ""
        
    results_text = json.dumps([{
        "title": r.get("title"), 
        "link": r.get("link"), 
        "snippet": r.get("snippet")
    } for r in search_results], indent=2)

    prompt = f"""
You are an AI assistant helping a job seeker find the direct application link for a specific role.
Job Details:
Company: {company}
Title: {title}

Below are the top search results. Identify the direct application link (e.g., Lever, Greenhouse, Workday, Ashby, or the company's own careers page). 
AVOID job boards like Indeed, LinkedIn, ZipRecruiter, BuiltIn, or Glassdoor if a direct link is available.
If there is a clear direct application link, provide it. Otherwise, if none seem direct, set is_direct_apply to false.

Search Results:
{results_text}
"""
    try:
        structured_llm = llm.with_structured_output(LinkValidation)
        result = structured_llm.invoke([HumanMessage(content=prompt)])
        if result.is_direct_apply:
            return result.direct_link
        return ""
    except Exception as e:
        print(f"Error validating link for {company}: {e}")
        return ""

def scrape_job_description(url: str) -> str:
    """Simple scrape of the job description from the URL."""
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # very basic text extraction, stripping excessive newlines
        text = soup.get_text(separator='\n')
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        return '\n'.join(lines)
    except Exception as e:
        print(f"Error scraping {url}: {e}")
        return ""

def main():
    input_file = "runway_remote_jobs.json"
    output_file = "validated_jobs.json"
    
    if not os.path.exists(input_file):
        print(f"Input file {input_file} not found.")
        return

    with open(input_file, 'r') as f:
        jobs = json.load(f)

    validated_jobs = []

    print(f"Loaded {len(jobs)} jobs. Starting validation process...")
    for idx, job in enumerate(jobs):
        company = job.get('company')
        title = job.get('title')
        print(f"\n[{idx+1}/{len(jobs)}] Processing: {company} - {title}")
        
        search_results = search_job_link(company, title)
        valid_link = validate_link_with_groq(company, title, search_results)
        
        if valid_link:
            print(f"  [+] Found link: {valid_link}")
            print(f"  [*] Extracting job description...")
            raw_text = scrape_job_description(valid_link)
            
            # Use Groq to clean up the description (extract just the relevant part)
            clean_prompt = f"Extract only the job description, responsibilities, and requirements from the following text for the role '{title}' at '{company}'. Keep it detailed but remove website navigation, headers, footers, and cookie notices.\n\nText:\n{raw_text[:8000]}"
            try:
                clean_jd = llm.invoke([HumanMessage(content=clean_prompt)]).content
            except Exception as e:
                print(f"  [-] Failed to clean JD: {e}")
                clean_jd = raw_text[:2000] # fallback

            job['application_link'] = valid_link
            job['job_description'] = clean_jd
            validated_jobs.append(job)
        else:
            print(f"  [-] No valid direct link found.")
            
        # small delay to avoid rate limits
        time.sleep(1)

    with open(output_file, 'w') as f:
        json.dump(validated_jobs, f, indent=2)
    print(f"\n[+] Saved {len(validated_jobs)} validated jobs to {output_file}.")

if __name__ == "__main__":
    main()
