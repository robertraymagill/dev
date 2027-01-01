import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { CommonModule } from '@angular/common';
import { ChangeDetectorRef, Component, ElementRef, HostListener, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { finalize, TimeoutError, timeout } from 'rxjs';
import { GalleryAdminComponent } from './gallery-admin.component';
import { DEFAULT_SITE_CONTENT, GalleryItem, SiteContent } from './site-content';

type ContactField = 'name' | 'phone' | 'email' | 'address' | 'description';

const contactFieldOrder: ContactField[] = [
  'name',
  'phone',
  'email',
  'address',
  'description',
];

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, GalleryAdminComponent],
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
          (click)="selectTab(tab.id)"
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
        <section *ngIf="activeTab === 'services'" class="services-page">
          <p class="services-copy">{{ site.services }}</p>
        </section>
        <div
          *ngIf="activeTab === 'gallery'"
          class="gallery-carousel"
          (touchstart)="onGalleryTouchStart($event)"
          (touchend)="onGalleryTouchEnd($event)"
          (touchcancel)="onGalleryTouchCancel()"
        >
          <div
            class="gallery-grid"
            [class.fading]="galleryFading"
            [style.grid-template-columns]="'repeat(' + galleryItemsPerView + ', minmax(0, 1fr))'"
            aria-live="polite"
          >
            <article *ngFor="let item of visibleGalleryItems" class="gallery-card">
              <img
                *ngIf="item.image; else photoPlaceholder"
                [src]="item.image"
                alt=""
                loading="lazy"
                decoding="async"
              >
              <ng-template #photoPlaceholder>
                <div class="gallery-photo-placeholder" role="img" aria-label="Photo coming soon">
                  Photo coming soon
                </div>
              </ng-template>
              <div class="gallery-card-copy">
                <blockquote *ngIf="item.quote" class="gallery-quote">{{ item.quote }}</blockquote>
                <p *ngIf="!item.quote" class="gallery-placeholder">Blurb coming soon.</p>
                <p *ngIf="item.attribution" class="gallery-attribution">— {{ item.attribution }}</p>
                <p *ngIf="!item.attribution" class="gallery-placeholder">Attribution coming soon.</p>
              </div>
            </article>
          </div>
          <div *ngIf="galleryPageCount > 1" class="gallery-controls" role="group" aria-label="Gallery pages">
            <button
              *ngFor="let pageIndex of galleryPageIndexes; let index = index"
              type="button"
              class="gallery-control"
              [class.gallery-control-active]="galleryPageIndex === pageIndex"
              [attr.aria-label]="'Show gallery page ' + (index + 1)"
              [attr.aria-current]="galleryPageIndex === pageIndex ? 'page' : null"
              (click)="selectGalleryPage(pageIndex)"
            ></button>
          </div>
        </div>
        <div *ngIf="activeTab === 'contact'" class="contact-page">
        <section class="contact-card" aria-labelledby="contact-title">
          <div class="contact-heading">
            <span class="contact-eyebrow">Let's talk about your trees</span>
            <h2 id="contact-title">Request a free arborist inspection</h2>
          </div>

          <form
            *ngIf="!contactSuccess"
            id="contact-form"
            name="contact-form"
            #contactForm
            class="contact-form"
            action="/api/contact"
            method="post"
            enctype="multipart/form-data"
            autocomplete="on"
            novalidate
            (submit)="submitContact($event, contactForm)"
          >
            <label class="form-field">
              <span>Name</span>
              <input
                id="contact-name"
                #contactNameInput
                type="text"
                name="name"
                autocomplete="name"
                maxlength="100"
                placeholder="Your full name"
                required
                [attr.aria-describedby]="fieldErrors['name'] ? 'name-error' : null"
                [attr.aria-invalid]="fieldErrors['name'] ? 'true' : null"
                (input)="onContactFieldInput(contactForm)"
              >
              <span *ngIf="fieldErrors['name']" id="name-error" class="field-error" aria-live="polite">
                {{ fieldErrors['name'] }}
              </span>
            </label>

            <label class="form-field">
              <span>Phone</span>
              <input
                id="contact-phone"
                type="tel"
                name="phone"
                autocomplete="tel"
                maxlength="40"
                required
                [attr.aria-describedby]="fieldErrors['phone'] ? 'phone-error' : null"
                [attr.aria-invalid]="fieldErrors['phone'] ? 'true' : null"
                (input)="onContactFieldInput(contactForm)"
              >
              <span *ngIf="fieldErrors['phone']" id="phone-error" class="field-error" aria-live="polite">
                {{ fieldErrors['phone'] }}
              </span>
            </label>

            <label class="form-field">
              <span>Email</span>
              <input
                id="contact-email"
                type="email"
                name="email"
                autocomplete="email"
                maxlength="254"
                required
                [attr.aria-describedby]="fieldErrors['email'] ? 'email-error' : null"
                [attr.aria-invalid]="fieldErrors['email'] ? 'true' : null"
                (input)="onContactFieldInput(contactForm)"
              >
              <span *ngIf="fieldErrors['email']" id="email-error" class="field-error" aria-live="polite">
                {{ fieldErrors['email'] }}
              </span>
            </label>

            <label class="form-field">
              <span>Property address</span>
              <input
                id="contact-address"
                type="text"
                name="address"
                autocomplete="street-address"
                maxlength="250"
                placeholder="Street, city, ZIP code"
                required
                [attr.aria-describedby]="fieldErrors['address'] ? 'address-error' : null"
                [attr.aria-invalid]="fieldErrors['address'] ? 'true' : null"
                (input)="onContactFieldInput(contactForm)"
              >
              <span *ngIf="fieldErrors['address']" id="address-error" class="field-error" aria-live="polite">
                {{ fieldErrors['address'] }}
              </span>
            </label>

            <label class="form-field form-field-wide">
              <span>How can we help?</span>
              <textarea
                name="description"
                rows="3"
                maxlength="2000"
                placeholder="Describe the work you need done, or any questions you have."
                required
                [attr.aria-describedby]="fieldErrors['description'] ? 'description-error' : null"
                [attr.aria-invalid]="fieldErrors['description'] ? 'true' : null"
                (input)="onContactFieldInput(contactForm)"
              ></textarea>
              <span *ngIf="fieldErrors['description']" id="description-error" class="field-error" aria-live="polite">
                {{ fieldErrors['description'] }}
              </span>
            </label>

            <div class="form-field form-field-wide">
              <label for="contact-photos">Photos <span class="optional-label">(optional)</span></label>
              <input
                id="contact-photos"
                class="photo-input"
                type="file"
                name="photos"
                accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
                multiple
                (change)="onPhotoSelection($event)"
              >
              <span class="field-hint" id="photo-help">
                Up to 3 JPG, PNG, or WebP images; 5 MB each.
              </span>
              <ul *ngIf="selectedPhotos.length" class="selected-photos" aria-label="Selected photos">
                <li *ngFor="let photo of selectedPhotos">{{ photo.name }}</li>
              </ul>
            </div>

            <div class="honeypot" aria-hidden="true">
              <label for="contact-website">Leave this field empty</label>
              <input
                id="contact-website"
                type="text"
                name="website"
                tabindex="-1"
                autocomplete="off"
              >
            </div>

            <p *ngIf="contactError" class="form-error form-field-wide" role="alert">
              {{ contactError }}
            </p>
            <button
              class="submit-button form-field-wide"
              type="submit"
              [disabled]="contactSubmitting"
            >
              {{ contactSubmitting ? 'Sending…' : 'Send estimate request' }}
            </button>
          </form>
          <p *ngIf="contactSuccess" class="form-success" role="status">
            {{ contactSuccess }}
          </p>
        </section>

        <div class="direct-contact">
          <h3>Prefer to reach us directly?</h3>
          <p class="direct-contact-links">
            <a [attr.aria-label]="'Email American Tree Care at ' + site.email" [href]="'mailto:' + site.email">
              {{ site.email }}
            </a>
            <span aria-hidden="true">|</span>
            <a [attr.aria-label]="'Call American Tree Care at ' + site.displayPhone" [href]="'tel:' + site.phone">
              {{ site.displayPhone }}
            </a>
          </p>
        </div>
        </div>
      </section>

      <div class="tagline-row">
        <div class="badge">
          <h2>{{ site.tagline }}</h2>
          <p>{{ site.taglineDetail }}</p>
        </div>
        <img class="isa-logo" src="images/isa-certified-arborist.png" alt="ISA Certified Arborist">
      </div>

      <p *ngIf="apiError" class="api-error" role="status">{{ apiError }}</p>
    </main>

    <footer>
      <p>&copy; {{ site.copyrightYear }} ATC</p>
      <nav *ngIf="adminAccessGranted" class="footer-admin-links" aria-label="Administration">
        <button type="button" class="gallery-admin-launch" (click)="openAdminEditor('services')">
          Services
        </button>
        <span aria-hidden="true">|</span>
        <button type="button" class="gallery-admin-launch" (click)="openAdminEditor('gallery')">
          Gallery
        </button>
      </nav>
      <button
        *ngIf="!adminAccessGranted"
        type="button"
        class="gallery-admin-launch"
        (click)="openAdminEditor('gallery')"
      >
        Admin sign in
      </button>
    </footer>

    <app-gallery-admin
      *ngIf="adminComponentInitialized"
      [hidden]="!galleryAdminOpen"
      [editorMode]="adminEditorMode"
      [adminToken]="adminAccessToken"
      (close)="closeGalleryAdmin()"
      (changed)="markSiteContentChanged()"
      (accessGranted)="onAdminAccessGranted($event)"
      (accessRevoked)="onAdminAccessRevoked()"
    ></app-gallery-admin>
  `,
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit, OnDestroy {
  @ViewChild('contactNameInput')
  set contactNameInput(input: ElementRef<HTMLInputElement> | undefined) {
    if (input) {
      setTimeout(() => {
        if (input.nativeElement.isConnected) {
          input.nativeElement.focus();
        }
      });
    }
  }

  site: SiteContent = DEFAULT_SITE_CONTENT;
  activeTab = 'contact';
  galleryItemsPerView = 1;
  galleryPageIndex = 0;
  galleryFading = false;
  galleryAdminOpen = false;
  adminComponentInitialized = false;
  adminAccessGranted = false;
  adminAccessToken = '';
  adminEditorMode: 'gallery' | 'services' = 'gallery';
  private galleryContentChanged = false;
  private readonly activeTabStorageKey = 'atc-active-tab';
  private readonly galleryAdminStorageKey = 'atc-gallery-admin-open';
  private readonly adminTokenStorageKey = 'atc-admin-token';
  private readonly adminEditorModeStorageKey = 'atc-admin-editor-mode';
  apiError = '';
  contactError = '';
  contactSuccess = '';
  contactSubmitting = false;
  hasAttemptedSubmit = false;
  selectedPhotos: File[] = [];
  fieldErrors: Partial<Record<ContactField, string>> = {};
  private galleryRotationTimeout: number | null = null;
  private galleryTransitionTimeout: number | null = null;
  private galleryTouchStartX: number | null = null;
  private galleryTouchStartY: number | null = null;

  constructor(
    private readonly http: HttpClient,
    private readonly changeDetector: ChangeDetectorRef,
  ) {}

  ngOnInit(): void {
    const savedTab = sessionStorage.getItem(this.activeTabStorageKey);
    if (savedTab && this.site.tabs.some((tab) => tab.id === savedTab)) {
      this.activeTab = savedTab;
    }
    this.galleryAdminOpen = sessionStorage.getItem(this.galleryAdminStorageKey) === 'true';
    this.adminComponentInitialized = this.galleryAdminOpen;
    this.adminEditorMode = sessionStorage.getItem(this.adminEditorModeStorageKey) === 'services'
      ? 'services'
      : 'gallery';
    this.adminAccessToken = sessionStorage.getItem(this.adminTokenStorageKey) ?? '';
    this.updateGalleryItemsPerView();
    this.refreshSiteContent();
    this.refreshAdminAccess();
  }

  refreshSiteContent(): void {
    this.http.get<SiteContent>('/api/site').subscribe({
      next: (content) => {
        this.site = content;
        this.apiError = '';
        this.galleryPageIndex = 0;
        this.scheduleGalleryRotation();
        this.changeDetector.markForCheck();
      },
      error: (error: unknown) => {
        console.error('Unable to load site content from the API.', error);
        this.apiError = 'Site content API is unavailable. Showing saved site content.';
        this.changeDetector.markForCheck();
      },
    });
  }

  markSiteContentChanged(): void {
    this.galleryContentChanged = true;
  }

  openAdminEditor(mode: 'gallery' | 'services'): void {
    this.adminEditorMode = mode;
    this.galleryAdminOpen = true;
    this.adminComponentInitialized = true;
    sessionStorage.setItem(this.galleryAdminStorageKey, 'true');
    sessionStorage.setItem(this.adminEditorModeStorageKey, mode);
  }

  closeGalleryAdmin(): void {
    this.galleryAdminOpen = false;
    sessionStorage.removeItem(this.galleryAdminStorageKey);
    if (this.galleryContentChanged) {
      this.galleryContentChanged = false;
      this.refreshSiteContent();
    }
  }

  onAdminAccessGranted(token: string): void {
    this.adminAccessGranted = true;
    this.adminAccessToken = token;
    sessionStorage.setItem(this.adminTokenStorageKey, token);
  }

  onAdminAccessRevoked(): void {
    this.adminAccessGranted = false;
    this.adminAccessToken = '';
    sessionStorage.removeItem(this.adminTokenStorageKey);
  }

  private refreshAdminAccess(): void {
    if (!this.adminAccessToken) {
      return;
    }
    this.http.get<{ email: string }>('/api/admin/session', {
      headers: { Authorization: `Bearer ${this.adminAccessToken}` },
    }).subscribe({
      next: () => {
        this.adminAccessGranted = true;
        this.changeDetector.markForCheck();
      },
      error: (error: unknown) => {
        if (
          error instanceof HttpErrorResponse
          && (error.status === 401 || error.status === 403)
        ) {
          this.onAdminAccessRevoked();
          return;
        }
        console.error('Unable to verify the saved admin session.', error);
      },
    });
  }

  ngOnDestroy(): void {
    this.stopGalleryRotation();
  }

  @HostListener('window:resize')
  onWindowResize(): void {
    this.updateGalleryItemsPerView();
  }

  selectTab(tabId: string): void {
    this.activeTab = tabId;
    sessionStorage.setItem(this.activeTabStorageKey, tabId);
    if (tabId === 'gallery') {
      this.scheduleGalleryRotation();
    } else {
      this.stopGalleryRotation();
    }
  }

  get visibleGalleryItems(): GalleryItem[] {
    const firstItem = this.galleryPageIndex * this.galleryItemsPerView;
    return this.site.gallery.slice(firstItem, firstItem + this.galleryItemsPerView);
  }

  get galleryPageCount(): number {
    return Math.ceil(this.site.gallery.length / this.galleryItemsPerView);
  }

  get galleryPageIndexes(): number[] {
    return Array.from({ length: this.galleryPageCount }, (_, index) => index);
  }

  selectGalleryPage(pageIndex: number): void {
    if (pageIndex >= 0 && pageIndex < this.galleryPageCount) {
      this.changeGalleryPage(pageIndex);
    }
  }

  onGalleryTouchStart(event: TouchEvent): void {
    if (this.galleryPageCount < 2) {
      return;
    }
    const touch = event.changedTouches.item(0);
    if (touch) {
      this.galleryTouchStartX = touch.clientX;
      this.galleryTouchStartY = touch.clientY;
    }
  }

  onGalleryTouchEnd(event: TouchEvent): void {
    const startX = this.galleryTouchStartX;
    const startY = this.galleryTouchStartY;
    const touch = event.changedTouches.item(0);
    this.onGalleryTouchCancel();
    if (startX === null || startY === null || !touch) {
      return;
    }

    const deltaX = touch.clientX - startX;
    const deltaY = touch.clientY - startY;
    if (Math.abs(deltaX) < 50 || Math.abs(deltaX) <= Math.abs(deltaY)) {
      return;
    }
    this.changeGalleryPage(this.galleryPageIndex + (deltaX < 0 ? 1 : -1));
  }

  onGalleryTouchCancel(): void {
    this.galleryTouchStartX = null;
    this.galleryTouchStartY = null;
  }

  private updateGalleryItemsPerView(): void {
    const itemCount = window.innerWidth <= 600 ? 1 : window.innerWidth <= 1000 ? 2 : 3;
    if (itemCount === this.galleryItemsPerView) {
      return;
    }
    this.galleryItemsPerView = itemCount;
    this.galleryPageIndex = 0;
    this.stopGalleryRotation();
    this.scheduleGalleryRotation();
  }

  private changeGalleryPage(pageIndex: number): void {
    if (this.galleryPageCount < 2) {
      return;
    }
    this.clearGalleryRotationTimeout();
    if (this.galleryTransitionTimeout !== null) {
      window.clearTimeout(this.galleryTransitionTimeout);
    }
    this.galleryFading = true;
    this.changeDetector.markForCheck();
    this.galleryTransitionTimeout = window.setTimeout(() => {
      this.galleryPageIndex = (pageIndex + this.galleryPageCount) % this.galleryPageCount;
      this.galleryFading = false;
      this.galleryTransitionTimeout = null;
      this.changeDetector.markForCheck();
      this.scheduleGalleryRotation();
    }, 350);
  }

  private scheduleGalleryRotation(): void {
    this.clearGalleryRotationTimeout();
    if (
      this.activeTab !== 'gallery'
      || this.galleryPageCount < 2
      || window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      return;
    }
    this.galleryRotationTimeout = window.setTimeout(() => {
      this.galleryRotationTimeout = null;
      this.changeGalleryPage(this.galleryPageIndex + 1);
    }, 7000);
  }

  private stopGalleryRotation(): void {
    this.clearGalleryRotationTimeout();
    if (this.galleryTransitionTimeout !== null) {
      window.clearTimeout(this.galleryTransitionTimeout);
      this.galleryTransitionTimeout = null;
    }
    this.galleryFading = false;
  }

  private clearGalleryRotationTimeout(): void {
    if (this.galleryRotationTimeout !== null) {
      window.clearTimeout(this.galleryRotationTimeout);
      this.galleryRotationTimeout = null;
    }
  }

  onPhotoSelection(event: Event): void {
    const input = event.target as HTMLInputElement;
    const photos = Array.from(input.files ?? []);
    const allowedTypes = new Set(['image/jpeg', 'image/png', 'image/webp']);

    if (photos.length > 3) {
      this.rejectPhotoSelection(input, 'Choose no more than 3 photos.');
      return;
    }
    if (photos.some((photo) => photo.size > 5 * 1024 * 1024)) {
      this.rejectPhotoSelection(input, 'Each photo must be 5 MB or smaller.');
      return;
    }
    if (photos.some((photo) => !allowedTypes.has(photo.type))) {
      this.rejectPhotoSelection(input, 'Photos must be JPG, PNG, or WebP images.');
      return;
    }

    this.contactError = '';
    this.selectedPhotos = photos;
  }

  submitContact(event: Event, form: HTMLFormElement): void {
    event.preventDefault();
    this.hasAttemptedSubmit = true;
    this.contactError = '';
    this.contactSuccess = '';
    if (!this.validateContactForm(form, true)) {
      return;
    }

    this.contactSubmitting = true;
    this.http.post<{ message: string; emailSent: boolean }>('/api/contact', new FormData(form)).pipe(
      timeout({ first: 60_000 }),
      finalize(() => {
        this.contactSubmitting = false;
        this.changeDetector.markForCheck();
      }),
    ).subscribe({
      next: (response) => {
        this.activeTab = 'contact';
        this.selectedPhotos = [];
        this.hasAttemptedSubmit = false;
        this.fieldErrors = {};
        form.reset();
        if (response.emailSent) {
          this.contactSuccess = response.message;
        } else {
          this.contactError = response.message;
        }
        this.changeDetector.markForCheck();
      },
      error: (error: unknown) => {
        console.error('Unable to submit the contact request.', error);
        this.activeTab = 'contact';
        this.contactError = error instanceof TimeoutError
          ? 'We could not confirm whether your request was received. Please contact us directly before trying again.'
          : this.contactErrorMessage(error);
        this.changeDetector.markForCheck();
      },
    });
  }

  onContactFieldInput(form: HTMLFormElement): void {
    if (this.hasAttemptedSubmit) {
      this.validateContactForm(form, false);
    }
  }

  private validateContactForm(form: HTMLFormElement, focusFirstInvalid: boolean): boolean {
    const errors: Partial<Record<ContactField, string>> = {};
    const name = form.elements.namedItem('name');
    const phone = form.elements.namedItem('phone');
    const email = form.elements.namedItem('email');
    const address = form.elements.namedItem('address');
    const description = form.elements.namedItem('description');

    if (name instanceof HTMLInputElement && !name.value.trim()) {
      errors.name = 'Name is required.';
    }
    if (phone instanceof HTMLInputElement) {
      if (!phone.value.trim()) {
        errors.phone = 'Phone is required.';
      } else {
        const digits = phone.value.replace(/\D/g, '');
        if (!/^\+?[0-9\s().-]+$/.test(phone.value.trim()) || digits.length < 7 || digits.length > 15) {
          errors.phone = 'Enter a valid phone number.';
        }
      }
    }
    if (email instanceof HTMLInputElement) {
      if (!email.value.trim()) {
        errors.email = 'Email is required.';
      } else if (email.validity.typeMismatch) {
        errors.email = 'Enter a valid email address.';
      }
    }
    if (address instanceof HTMLInputElement && !address.value.trim()) {
      errors.address = 'Address is required.';
    }
    if (description instanceof HTMLTextAreaElement && !description.value.trim()) {
      errors.description = 'Description is required.';
    }

    this.fieldErrors = errors;
    if (focusFirstInvalid) {
      const firstInvalidField = contactFieldOrder.find((field) => errors[field]);
      const firstInvalidElement = firstInvalidField
        ? form.elements.namedItem(firstInvalidField)
        : null;
      if (firstInvalidElement instanceof HTMLElement) {
        firstInvalidElement.focus();
      }
    }

    return Object.keys(errors).length === 0;
  }

  private rejectPhotoSelection(input: HTMLInputElement, message: string): void {
    input.value = '';
    this.selectedPhotos = [];
    this.contactError = message;
  }

  private contactErrorMessage(error: unknown): string {
    if (error instanceof HttpErrorResponse && error.status === 413) {
      return 'The request is too large. Remove a photo or choose smaller images.';
    }
    if (error instanceof HttpErrorResponse && error.status === 415) {
      return 'One of the selected photos is not a supported image type.';
    }
    if (error instanceof HttpErrorResponse && error.status === 429) {
      return 'Too many requests were sent for this email. Please try again later.';
    }
    return 'We could not save your request. Please try again, or contact us by email or phone.';
  }

}
