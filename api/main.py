from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


class SiteTab(BaseModel):
    id: str
    label: str


class SiteContent(BaseModel):
    businessName: str
    welcome: str
    services: str
    gallery: str
    about: str
    email: str
    phone: str
    displayPhone: str
    tagline: str
    taglineDetail: str
    copyrightYear: int
    tabs: list[SiteTab]


app = FastAPI(title="American Tree Care API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200", "http://127.0.0.1:4200"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

SITE_CONTENT = SiteContent(
    businessName="American Tree Care",
    welcome="Welcome to American Tree Care.",
    services="Tree pruning, removals, and plant healthcare.",
    gallery="All my good pictures and videos are too big to share",
    about="ISA Certified Arborist serving Golden, CO and surrounding area.",
    email="rob@americantreecareco.com",
    phone="+13033040036",
    displayPhone="(303) 304-0036",
    tagline="Quality arboriculture",
    taglineDetail="At reasonable prices",
    copyrightYear=2026,
    tabs=[
        SiteTab(id="home", label="Home"),
        SiteTab(id="services", label="Services"),
        SiteTab(id="gallery", label="Gallery"),
        SiteTab(id="about", label="About"),
        SiteTab(id="contact", label="Contact"),
    ],
)


@app.get("/api/site", response_model=SiteContent)
def get_site_content() -> SiteContent:
    return SITE_CONTENT


@app.get("/api/health")
def get_health() -> dict[str, str]:
    return {"status": "ok"}
