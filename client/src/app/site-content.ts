export interface SiteTab {
  id: string;
  label: string;
}

export interface SiteContent {
  businessName: string;
  welcome: string;
  services: string;
  gallery: string;
  about: string;
  email: string;
  phone: string;
  displayPhone: string;
  tagline: string;
  taglineDetail: string;
  copyrightYear: number;
  tabs: SiteTab[];
}

export const DEFAULT_SITE_CONTENT: SiteContent = {
  businessName: 'American Tree Care',
  welcome: 'Welcome to American Tree Care.',
  services: 'Tree pruning, removals, and plant healthcare.',
  gallery: 'All my good pictures and videos are too big to share',
  about: 'ISA Certified Arborist serving Golden, CO and surrounding area.',
  email: 'rob@americantreecareco.com',
  phone: '+13033040036',
  displayPhone: '(303) 304-0036',
  tagline: 'Quality arboriculture',
  taglineDetail: 'At reasonable prices',
  copyrightYear: 2026,
  tabs: [
    { id: 'home', label: 'Home' },
    { id: 'services', label: 'Services' },
    { id: 'gallery', label: 'Gallery' },
    { id: 'about', label: 'About' },
    { id: 'contact', label: 'Contact' },
  ],
};
