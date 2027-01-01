import { CommonModule } from '@angular/common';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectorRef, Component, ElementRef, EventEmitter, Input, OnChanges, OnDestroy, OnInit, Output, SimpleChanges, ViewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';
import { GalleryItem } from './site-content';

interface GalleryAdminConfig {
  clientId: string;
}

interface ServicesContent {
  services: string;
}

interface GalleryAdminSession {
  email: string;
}

interface GoogleCredentialResponse {
  credential: string;
}

interface GoogleIdentityApi {
  accounts: {
    id: {
      initialize(options: {
        client_id: string;
        callback: (response: GoogleCredentialResponse) => void;
      }): void;
      renderButton(
        container: HTMLElement,
        options: { theme: 'outline'; size: 'large'; text: 'continue_with'; shape: 'pill' },
      ): void;
      disableAutoSelect(): void;
    };
  };
}

declare global {
  interface Window {
    google?: GoogleIdentityApi;
  }
}

@Component({
  selector: 'app-gallery-admin',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
    <div class="gallery-admin-backdrop">
      <section
        class="gallery-admin-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="gallery-admin-title"
      >
        <header class="gallery-admin-header">
          <h2 id="gallery-admin-title">{{ editorMode === 'services' ? 'Manage services' : 'Manage gallery' }}</h2>
          <button type="button" class="gallery-admin-close" (click)="close.emit()">Close</button>
        </header>

        <p *ngIf="loadingConfig">Loading sign-in settings...</p>
        <div *ngIf="!hasGalleryAccess && !loadingConfig">
          <p>Continue with your authorized Google account.</p>
          <div #googleSignInButton></div>
          <p *ngIf="adminBusy">Verifying Google sign-in...</p>
        </div>

        <div *ngIf="hasGalleryAccess" class="gallery-admin-content">
          <div class="gallery-admin-account">
            <span>Signed in as {{ adminEmail }}</span>
            <button
              type="button"
              class="gallery-admin-button"
              (click)="signOut()"
            >
              Sign out
            </button>
          </div>

          <p *ngIf="adminMessage" class="gallery-admin-message" role="status">{{ adminMessage }}</p>

          <form
            *ngIf="editorMode === 'services'"
            class="gallery-upload-form services-admin-form"
            (ngSubmit)="saveServicesText()"
          >
            <h3>Services page text</h3>
            <label>
              Text
              <textarea name="servicesText" [(ngModel)]="servicesText" maxlength="10000" required></textarea>
            </label>
            <button type="submit" class="gallery-admin-button" [disabled]="adminBusy">
              {{ adminBusy ? 'Saving...' : 'Save services text' }}
            </button>
          </form>

          <ng-container *ngIf="editorMode === 'gallery'">
          <section class="gallery-admin-section">
            <h3>Active listings</h3>
            <p class="gallery-admin-message">
              New and reactivated listings appear at the end of the public gallery.
            </p>
            <div class="gallery-admin-grid">
              <ng-container *ngFor="let item of listedGallery; let index = index">
                <ng-container *ngTemplateOutlet="galleryCard; context: { $implicit: item, index: index }"></ng-container>
              </ng-container>
            </div>
          </section>

          <form class="gallery-upload-form" (ngSubmit)="uploadGalleryImage()">
            <h3>Add a photo</h3>
            <label>
              Photo
              <input
                type="file"
                accept="image/*"
                required
                #galleryPhotoInput
                (change)="onPhotoSelected($event)"
              >
            </label>
            <p class="gallery-admin-message">Choose an image up to 25 MB; it is resized and saved as WebP at 500 KB or less.</p>
            <article *ngIf="selectedPhotoPreviewUrl" class="gallery-admin-item gallery-upload-preview">
              <div class="gallery-admin-photo">
                <img [src]="selectedPhotoPreviewUrl" alt="">
              </div>
              <div class="gallery-admin-card-copy">
                <blockquote *ngIf="newQuote">{{ newQuote }}</blockquote>
                <p *ngIf="newAttribution" class="gallery-admin-attribution">— {{ newAttribution }}</p>
              </div>
            </article>
            <label>
              Blurb
              <textarea name="newQuote" [(ngModel)]="newQuote" maxlength="1000"></textarea>
            </label>
            <label>
              Attribution
              <input name="newAttribution" [(ngModel)]="newAttribution" maxlength="200">
            </label>
            <button type="submit" class="gallery-admin-button" [disabled]="!selectedPhoto || adminBusy">
              {{ adminBusy ? 'Saving...' : 'Add to gallery' }}
            </button>
          </form>

          <section *ngIf="unlistedGallery.length" class="gallery-admin-section">
            <h3>Not listed</h3>
            <p class="gallery-admin-message">
              These items stay saved but do not appear in the public gallery.
            </p>
            <div class="gallery-admin-grid">
              <ng-container *ngFor="let item of unlistedGallery; let index = index">
                <ng-container *ngTemplateOutlet="galleryCard; context: { $implicit: item, index: index }"></ng-container>
              </ng-container>
            </div>
          </section>

          <ng-template #galleryCard let-item let-index="index">
            <article
              class="gallery-admin-item gallery-card"
              [class.gallery-admin-item-unlisted]="item.listed === false"
            >
              <div class="gallery-admin-photo">
                <img *ngIf="item.image" [src]="replacementPhotoPreviews[item.image] || item.image" alt="">
                <img *ngIf="!item.image && placeholderPhotoPreviewUrl" [src]="placeholderPhotoPreviewUrl" alt="">
                <div *ngIf="!item.image && !placeholderPhotoPreviewUrl" class="gallery-photo-placeholder">Photo coming soon</div>
              </div>
              <div class="gallery-admin-card-copy">
                <ng-container *ngIf="item.image; else readOnlyQuote">
                  <label>
                    Blurb
                    <textarea
                      [ngModel]="item.quote || ''"
                      (ngModelChange)="item.quote = $event"
                      [name]="'quote-' + index"
                      maxlength="1000"
                    ></textarea>
                  </label>
                  <label>
                    Attribution
                    <input
                      [ngModel]="item.attribution || ''"
                      (ngModelChange)="item.attribution = $event"
                      [name]="'attribution-' + index"
                      maxlength="200"
                    >
                  </label>
                  <button
                    type="button"
                    class="gallery-admin-button"
                    [disabled]="adminBusy"
                    (click)="saveMetadata(item)"
                  >
                    Save wording
                  </button>
                </ng-container>
                <ng-template #readOnlyQuote>
                  <blockquote *ngIf="item.quote">{{ item.quote }}</blockquote>
                  <p *ngIf="item.attribution" class="gallery-admin-attribution">— {{ item.attribution }}</p>
                </ng-template>
                <p *ngIf="item.listed === false" class="gallery-admin-message">
                  Not listed publicly.
                </p>
              </div>
              <div class="gallery-admin-card-actions">
                <button
                  *ngIf="item.listed !== false"
                  type="button"
                  class="gallery-admin-button gallery-admin-delete"
                  [disabled]="adminBusy"
                  (click)="deleteGalleryItem(item)"
                >
                  Remove from gallery
                </button>
                <button
                  *ngIf="item.listed === false"
                  type="button"
                  class="gallery-admin-button"
                  [disabled]="adminBusy"
                  (click)="setGalleryItemListed(item, true)"
                >
                  List in gallery
                </button>
                <details class="gallery-admin-tools">
                  <summary>Photo options</summary>
                  <button
                    *ngIf="item.image"
                    type="button"
                    class="gallery-admin-button gallery-admin-delete"
                    [disabled]="adminBusy"
                    (click)="permanentlyDeleteGalleryImage(item)"
                  >
                    Delete image permanently
                  </button>
                  <label>
                    {{ item.image ? 'Replace photo' : 'Attach photo to quote' }}
                    <input
                      type="file"
                      accept="image/*"
                      (change)="item.image ? onReplacementPhotoSelected($event, item.image) : onPlaceholderPhotoSelected($event)"
                    >
                  </label>
                  <button
                    *ngIf="item.image"
                    type="button"
                    class="gallery-admin-button"
                    [disabled]="!replacementPhotos[item.image] || adminBusy"
                    (click)="replaceGalleryImage(item.image)"
                  >
                    Replace photo
                  </button>
                  <button
                    *ngIf="!item.image"
                    type="button"
                    class="gallery-admin-button"
                    [disabled]="!placeholderPhoto || adminBusy"
                    (click)="attachPlaceholderPhoto(item)"
                  >
                    Attach photo
                  </button>
                </details>
              </div>
            </article>
          </ng-template>
          </ng-container>
        </div>

        <p *ngIf="adminError" class="gallery-admin-error" role="alert">{{ adminError }}</p>
      </section>
    </div>
  `,
  styleUrl: './gallery-admin.component.css',
})
export class GalleryAdminComponent implements OnChanges, OnInit, OnDestroy {
  gallery: GalleryItem[] = [];
  @Input() editorMode: 'gallery' | 'services' = 'gallery';
  @Input() adminToken = '';
  @Output() close = new EventEmitter<void>();
  @Output() changed = new EventEmitter<void>();
  @Output() accessGranted = new EventEmitter<string>();
  @Output() accessRevoked = new EventEmitter<void>();

  @ViewChild('googleSignInButton')
  set googleSignInButton(element: ElementRef<HTMLDivElement> | undefined) {
    this.googleButtonContainer = element?.nativeElement ?? null;
    this.googleButtonRendered = false;
    this.renderGoogleSignInButton();
  }

  adminEmail = '';
  adminError = '';
  adminMessage = '';
  adminBusy = false;
  adminSessionVerified = false;
  loadingConfig = true;
  newQuote = '';
  newAttribution = '';
  servicesText = '';
  placeholderPhoto: File | null = null;
  placeholderPhotoPreviewUrl: string | null = null;
  replacementPhotos: Record<string, File | undefined> = {};
  replacementPhotoPreviews: Record<string, string | undefined> = {};
  selectedPhoto: File | null = null;
  selectedPhotoPreviewUrl: string | null = null;
  @ViewChild('galleryPhotoInput') private galleryPhotoInput?: ElementRef<HTMLInputElement>;
  private clientId = '';
  private googleIdentityLoaded = false;
  private googleButtonRendered = false;
  private googleButtonContainer: HTMLDivElement | null = null;

  constructor(
    private readonly http: HttpClient,
    private readonly changeDetector: ChangeDetectorRef,
  ) {}

  get hasGalleryAccess(): boolean {
    return this.adminSessionVerified;
  }

  get listedGallery(): GalleryItem[] {
    return this.gallery.filter((item) => item.listed !== false);
  }

  get unlistedGallery(): GalleryItem[] {
    return this.gallery.filter((item) => item.listed === false);
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (
      !this.loadingConfig
      && this.hasGalleryAccess
      && changes['editorMode']
    ) {
      this.loadEditorContent();
    }
  }

  ngOnInit(): void {
    this.http.get<GalleryAdminConfig>('/api/admin/config').subscribe({
      next: (config) => {
        this.clientId = config.clientId;
        this.loadingConfig = false;
        if (this.adminToken) {
          this.verifyGoogleCredential(this.adminToken);
          this.changeDetector.markForCheck();
          return;
        }
        if (!this.clientId) {
          this.adminError = 'Google sign-in is not configured for this site yet.';
          this.changeDetector.markForCheck();
          return;
        }
        this.initializeGoogleSignIn();
        this.changeDetector.markForCheck();
      },
      error: (error: unknown) => {
        console.error('Unable to load gallery admin settings.', error);
        this.loadingConfig = false;
        this.adminError = this.getErrorMessage(error);
        this.changeDetector.markForCheck();
      },
    });
  }

  ngOnDestroy(): void {
    this.selectedPhotoPreviewUrl = this.replacePhotoPreview(this.selectedPhotoPreviewUrl, null);
    this.placeholderPhotoPreviewUrl = this.replacePhotoPreview(this.placeholderPhotoPreviewUrl, null);
    Object.keys(this.replacementPhotoPreviews).forEach((imageUrl) => {
      this.clearReplacementPhotoPreview(imageUrl);
    });
  }

  onPhotoSelected(event: Event): void {
    this.selectedPhoto = this.validatePhotoSelection(event);
    this.selectedPhotoPreviewUrl = this.replacePhotoPreview(this.selectedPhotoPreviewUrl, this.selectedPhoto);
  }

  onPlaceholderPhotoSelected(event: Event): void {
    this.placeholderPhoto = this.validatePhotoSelection(event);
    this.placeholderPhotoPreviewUrl = this.replacePhotoPreview(
      this.placeholderPhotoPreviewUrl,
      this.placeholderPhoto,
    );
  }

  onReplacementPhotoSelected(event: Event, imageUrl: string): void {
    this.clearReplacementPhotoPreview(imageUrl);
    const photo = this.validatePhotoSelection(event);
    if (photo) {
      this.replacementPhotos[imageUrl] = photo;
      this.replacementPhotoPreviews[imageUrl] = URL.createObjectURL(photo);
    } else {
      delete this.replacementPhotos[imageUrl];
    }
  }

  uploadGalleryImage(): void {
    if (!this.selectedPhoto || !this.hasGalleryAccess) {
      return;
    }
    const formData = new FormData();
    formData.append('photo', this.selectedPhoto, this.selectedPhoto.name);
    formData.append('quote', this.newQuote);
    formData.append('attribution', this.newAttribution);
    this.adminBusy = true;
    this.adminError = '';
    this.adminMessage = '';
    this.http.post<GalleryItem>('/api/admin/gallery', formData, {
      headers: this.authorizationHeaders(),
    }).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: () => {
        this.adminMessage = 'Photo and gallery details saved.';
        this.selectedPhoto = null;
        this.selectedPhotoPreviewUrl = this.replacePhotoPreview(this.selectedPhotoPreviewUrl, null);
        if (this.galleryPhotoInput) {
          this.galleryPhotoInput.nativeElement.value = '';
        }
        this.newQuote = '';
        this.newAttribution = '';
        this.loadAdminGallery();
        this.changed.emit();
      },
      error: (error: unknown) => {
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  attachPlaceholderPhoto(item: GalleryItem): void {
    if (!this.placeholderPhoto || !this.hasGalleryAccess) {
      return;
    }
    const formData = new FormData();
    formData.append('photo', this.placeholderPhoto, this.placeholderPhoto.name);
    formData.append('existing_item', 'raul-hernandez');
    formData.append('quote', item.quote ?? '');
    formData.append('attribution', item.attribution ?? '');
    this.adminBusy = true;
    this.adminError = '';
    this.adminMessage = '';
    this.http.post<GalleryItem>('/api/admin/gallery', formData, {
      headers: this.authorizationHeaders(),
    }).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: () => {
        this.placeholderPhoto = null;
        this.placeholderPhotoPreviewUrl = this.replacePhotoPreview(this.placeholderPhotoPreviewUrl, null);
        this.adminMessage = 'Photo attached to the existing quote.';
        this.loadAdminGallery();
        this.changed.emit();
      },
      error: (error: unknown) => {
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  replaceGalleryImage(imageUrl: string): void {
    const filename = this.getFilename(imageUrl);
    const photo = this.replacementPhotos[imageUrl];
    if (!photo || !filename || !this.hasGalleryAccess) {
      return;
    }
    const formData = new FormData();
    formData.append('photo', photo, photo.name);
    this.adminBusy = true;
    this.adminError = '';
    this.adminMessage = '';
    this.http.put<{ message: string; image: string }>(
      `/api/admin/gallery/${encodeURIComponent(filename)}/image`,
      formData,
      { headers: this.authorizationHeaders() },
    ).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: () => {
        delete this.replacementPhotos[imageUrl];
        this.clearReplacementPhotoPreview(imageUrl);
        this.adminMessage = 'Gallery photo replaced.';
        this.loadAdminGallery();
        this.changed.emit();
      },
      error: (error: unknown) => {
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  deleteGalleryItem(item: GalleryItem): void {
    if (!this.hasGalleryAccess) {
      return;
    }
    const label = item.image
      ? this.getFilename(item.image)
      : item.attribution || 'this quote';
    if (!window.confirm(`Stop listing ${label}? Its files will remain in images/gallery.`)) {
      return;
    }
    const filename = item.image ? this.getFilename(item.image) : 'raul-hernandez';
    this.adminBusy = true;
    this.adminError = '';
    this.adminMessage = '';
    this.http.delete<{ message: string }>(
      `/api/admin/gallery/${encodeURIComponent(filename)}`,
      { headers: this.authorizationHeaders() },
    ).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: () => {
        this.adminMessage = 'Removed from the gallery listing. Files were kept.';
        this.loadAdminGallery();
        this.changed.emit();
      },
      error: (error: unknown) => {
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  permanentlyDeleteGalleryImage(item: GalleryItem): void {
    if (!item.image || !this.hasGalleryAccess) {
      return;
    }
    const filename = this.getFilename(item.image);
    if (!window.confirm(`Permanently delete ${filename} and its wording? This cannot be undone.`)) {
      return;
    }
    this.adminBusy = true;
    this.adminError = '';
    this.adminMessage = '';
    this.http.delete<{ message: string }>(
      `/api/admin/gallery/${encodeURIComponent(filename)}/permanent`,
      { headers: this.authorizationHeaders() },
    ).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: (response) => {
        this.adminMessage = response.message;
        this.loadAdminGallery();
        this.changed.emit();
      },
      error: (error: unknown) => {
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  setGalleryItemListed(item: GalleryItem, listed: boolean): void {
    const filename = item.image ? this.getFilename(item.image) : 'raul-hernandez';
    this.adminBusy = true;
    this.adminError = '';
    this.adminMessage = '';
    this.http.put<{ listed: boolean }>(
      `/api/admin/gallery/${encodeURIComponent(filename)}/listing`,
      { listed },
      { headers: this.authorizationHeaders() },
    ).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: () => {
        this.adminMessage = listed ? 'Item is listed in the gallery.' : 'Item is unlisted; files were kept.';
        this.loadAdminGallery();
        this.changed.emit();
      },
      error: (error: unknown) => {
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  saveMetadata(item: GalleryItem): void {
    if (!item.image || !this.hasGalleryAccess) {
      return;
    }
    const filename = this.getFilename(item.image);
    if (!filename) {
      this.adminError = 'The gallery photo filename is missing.';
      return;
    }
    this.adminBusy = true;
    this.adminError = '';
    this.adminMessage = '';
    this.http.put<GalleryItem>(`/api/admin/gallery/${encodeURIComponent(filename)}`, {
      alt: item.alt,
      quote: item.quote,
      attribution: item.attribution,
      listed: item.listed !== false,
    }, {
      headers: this.authorizationHeaders(),
    }).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: () => {
        this.adminMessage = 'Gallery wording saved.';
        this.loadAdminGallery();
        this.changed.emit();
      },
      error: (error: unknown) => {
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  signOut(): void {
    this.adminToken = '';
    this.adminSessionVerified = false;
    this.adminEmail = '';
    this.gallery = [];
    this.servicesText = '';
    this.accessRevoked.emit();
    window.google?.accounts.id.disableAutoSelect();
  }

  saveServicesText(): void {
    if (!this.hasGalleryAccess || !this.servicesText.trim()) {
      this.adminError = 'Services text cannot be empty.';
      return;
    }
    this.adminBusy = true;
    this.adminError = '';
    this.adminMessage = '';
    this.http.put<ServicesContent>('/api/admin/services', {
      services: this.servicesText,
    }, {
      headers: this.authorizationHeaders(),
    }).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: (content) => {
        this.servicesText = content.services;
        this.adminMessage = 'Services text saved.';
        this.changed.emit();
      },
      error: (error: unknown) => {
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  private loadEditorContent(): void {
    if (this.editorMode === 'services') {
      this.loadAdminServices();
    } else {
      this.loadAdminGallery();
    }
  }

  private loadAdminServices(): void {
    this.http.get<ServicesContent>('/api/admin/services', {
      headers: this.authorizationHeaders(),
    }).subscribe({
      next: (content) => {
        this.servicesText = content.services;
        this.changeDetector.markForCheck();
      },
      error: (error: unknown) => {
        console.error('Unable to load services editor content.', error);
        this.adminError = this.getErrorMessage(error);
        this.changeDetector.markForCheck();
      },
    });
  }

  private loadGoogleIdentityScript(): Promise<void> {
    if (window.google) {
      return Promise.resolve();
    }
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://accounts.google.com/gsi/client';
      script.async = true;
      script.defer = true;
      script.onload = () => resolve();
      script.onerror = () => {
        script.remove();
        reject(new Error('Google Identity Services failed to load.'));
      };
      document.head.appendChild(script);
    });
  }

  private initializeGoogleSignIn(): void {
    if (this.googleIdentityLoaded) {
      this.renderGoogleSignInButton();
      return;
    }
    this.loadGoogleIdentityScript()
      .then(() => {
        this.googleIdentityLoaded = true;
        this.renderGoogleSignInButton();
      })
      .catch((error: unknown) => {
        console.error('Unable to load Google sign-in.', error);
        this.adminError = 'Unable to load Google sign-in. Check your connection and try again.';
        this.changeDetector.markForCheck();
      });
  }

  private renderGoogleSignInButton(): void {
    if (
      !this.googleIdentityLoaded
      || !this.googleButtonContainer
      || !window.google
      || !this.clientId
      || this.googleButtonRendered
    ) {
      return;
    }
    this.googleButtonContainer.replaceChildren();
    window.google.accounts.id.initialize({
      client_id: this.clientId,
      callback: (response) => {
        this.verifyGoogleCredential(response.credential);
      },
    });
    window.google.accounts.id.renderButton(this.googleButtonContainer, {
      theme: 'outline',
      size: 'large',
      text: 'continue_with',
      shape: 'pill',
    });
    this.googleButtonRendered = true;
  }

  private loadAdminGallery(): void {
    this.http.get<GalleryItem[]>('/api/admin/gallery', {
      headers: this.authorizationHeaders(),
    }).subscribe({
      next: (gallery) => {
        this.gallery = gallery;
        this.changeDetector.markForCheck();
      },
      error: (error: unknown) => {
        console.error('Unable to load gallery editor items.', error);
        this.adminError = this.getErrorMessage(error);
        this.changeDetector.markForCheck();
      },
    });
  }

  private verifyGoogleCredential(credential: string): void {
    this.adminBusy = true;
    this.adminError = '';
    this.http.get<GalleryAdminSession>('/api/admin/session', {
      headers: { Authorization: `Bearer ${credential}` },
    }).pipe(finalize(() => {
      this.adminBusy = false;
      this.changeDetector.markForCheck();
    })).subscribe({
      next: (session) => {
        this.adminToken = credential;
        this.adminSessionVerified = true;
        this.adminEmail = session.email;
        this.accessGranted.emit(credential);
        this.loadEditorContent();
      },
      error: (error: unknown) => {
        if (
          error instanceof HttpErrorResponse
          && (error.status === 401 || error.status === 403)
        ) {
          this.initializeGoogleSignIn();
        }
        this.adminError = this.getErrorMessage(error);
      },
    });
  }

  private validatePhotoSelection(event: Event): File | null {
    const input = event.target as HTMLInputElement;
    const photo = input.files?.[0] ?? null;
    if (!photo) {
      return null;
    }
    if (photo.size > 25 * 1024 * 1024) {
      this.adminError = 'Choose an image smaller than 25 MB.';
      input.value = '';
      return null;
    }
    if (photo.type && !photo.type.startsWith('image/')) {
      this.adminError = 'Choose an image file.';
      input.value = '';
      return null;
    }
    this.adminError = '';
    return photo;
  }

  private replacePhotoPreview(currentUrl: string | null, photo: File | null): string | null {
    if (currentUrl) {
      URL.revokeObjectURL(currentUrl);
    }
    return photo ? URL.createObjectURL(photo) : null;
  }

  private clearReplacementPhotoPreview(imageUrl: string): void {
    const previewUrl = this.replacementPhotoPreviews[imageUrl];
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
    }
    delete this.replacementPhotoPreviews[imageUrl];
  }

  private getFilename(imageUrl: string): string {
    return decodeURIComponent(imageUrl.split('/').pop() ?? '');
  }

  private authorizationHeaders(): Record<string, string> {
    return this.adminToken ? { Authorization: `Bearer ${this.adminToken}` } : {};
  }

  private getErrorMessage(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      if (error.status === 401 || error.status === 403) {
        this.adminToken = '';
        this.adminSessionVerified = false;
        this.adminEmail = '';
        this.accessRevoked.emit();
      }
      const detail: unknown = error.error && typeof error.error === 'object'
        ? Reflect.get(error.error, 'detail')
        : undefined;
      if (typeof detail === 'string') {
        return detail;
      }
      return `Request failed (${error.status}).`;
    }
    return 'An unexpected gallery administration error occurred.';
  }
}
