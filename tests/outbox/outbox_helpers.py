from job_outreach.models import Company, EmailAddress, Person


def add_person(repo, pid="jane", domain="stripe.com", *, status="approved", email=True, degree=2):
    if repo.get(Company, domain) is None:
        repo.upsert(
            Company,
            {
                "domain": domain,
                "name": domain.split(".")[0].title(),
                "status": "confirmed",
                "email_pattern": "{first}.{last}",
                "pattern_source": "provider",
                "mx_ok": True,
            },
        )
    repo.upsert(
        Person,
        {
            "linkedin_id": pid,
            "full_name": f"{pid.title()} Doe",
            "first": pid.title(),
            "last": "Doe",
            "company_domain": domain,
            "title": "EM",
            "contact_type": "hiring_manager",
            "linkedin_url": f"https://www.linkedin.com/in/{pid}",
            "degree": degree,
            "why": "payments infra",
            "status": status,
        },
    )
    if email:
        repo.upsert(
            EmailAddress,
            {"person_id": pid, "address": f"{pid}.doe@{domain}", "origin": "derived"},
        )
