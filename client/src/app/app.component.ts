import { HttpClient } from '@angular/common/http';
import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { DEFAULT_SITE_CONTENT, SiteContent } from './site-content';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule],
  template: `
    <header>
      <h1>
        <img src="images/ATC%20Logo50.png" alt="">
        {{ site.businessName }}
      </h1>
    </header>

    <main class="container">
      <nav class="tab-bar" role="tablist" aria-label="Main navigation">
        <button
          *ngFor="let tab of site.tabs"
          class="tab-btn"
          [class.active]="activeTab === tab.id"
          [attr.aria-selected]="activeTab === tab.id"
          [attr.aria-controls]="'panel-' + tab.id"
          [id]="'tab-' + tab.id"
          role="tab"
          type="button"
          (click)="activeTab = tab.id"
        >
          {{ tab.label }}
        </button>
      </nav>

      <section
        class="tab-panel"
        role="tabpanel"
        [id]="'panel-' + activeTab"
        [attr.aria-labelledby]="'tab-' + activeTab"
      >
        <p *ngIf="activeTab === 'home'">{{ site.welcome }}</p>
        <p *ngIf="activeTab === 'services'">{{ site.services }}</p>
        <p *ngIf="activeTab === 'gallery'">{{ site.gallery }}</p>
        <p *ngIf="activeTab === 'about'">{{ site.about }}</p>
        <div *ngIf="activeTab === 'contact'">
          <p>
            Email:
            <a [href]="'mailto:' + site.email">{{ site.email }}</a>
          </p>
          <p>
            Phone:
            <a [href]="'tel:' + site.phone">{{ site.displayPhone }}</a>
          </p>
        </div>
      </section>

      <div class="badge">
        <h2>{{ site.tagline }}</h2>
        <p>{{ site.taglineDetail }}</p>
      </div>

      <p *ngIf="apiError" class="api-error" role="status">{{ apiError }}</p>
    </main>

    <footer>
      <p>&copy; {{ site.copyrightYear }} ATC</p>
    </footer>
  `,
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit {
  site: SiteContent = DEFAULT_SITE_CONTENT;
  activeTab = 'home';
  apiError = '';

  constructor(private readonly http: HttpClient) {}

  ngOnInit(): void {
    this.http.get<SiteContent>('/api/site').subscribe({
      next: (content) => {
        this.site = content;
      },
      error: (error: unknown) => {
        console.error('Unable to load site content from the API.', error);
        this.apiError = 'Site content API is unavailable. Showing saved site content.';
      },
    });
  }
}
