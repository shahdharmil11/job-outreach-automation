from job_outreach.models import Company, Role


def add_role(repo, job, domain, score, status="new"):
    if repo.get(Company, domain) is None:
        repo.upsert(Company, {"domain": domain, "name": domain.split(".")[0].title()})
    repo.upsert(
        Role,
        {
            "source": "jobright",
            "source_job_id": job,
            "company": domain.split(".")[0].title(),
            "company_domain": domain,
            "title": "SWE",
            "job_url": f"https://jobright.ai/jobs/info/{job}",
            "score": score,
            "status": status,
        },
    )
