export interface SiteTab {
  id: string;
  label: string;
}

export interface SiteContent {
  businessName: string;
  services: string;
  gallery: string;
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
  services: 'Tree pruning, removals, and plant healthcare. ISA Certified Arborist serving Golden, CO and the surrounding area.',
  gallery: 'All my good pictures and videos are too big to share',
  email: 'rob@americantreecareco.com',
  phone: '+13033040036',
  displayPhone: '(303) 304-0036',
  tagline: 'Quality arboriculture',
  taglineDetail: 'At reasonable prices',
  copyrightYear: 2026,
  tabs: [
    { id: 'contact', label: 'Contact' },
    { id: 'services', label: 'Services' },
    { id: 'gallery', label: 'Gallery' },
  ],
};
