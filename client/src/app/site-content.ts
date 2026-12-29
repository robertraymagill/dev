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
  services: [
    'We focus on tree pruning, removals, and plant healthcare.',
    'Our approach is holistic because tree health depends on the health of the surrounding soil and plants.',
    'We offer a full range of services to maintain and improve the health and beauty of your trees and property.',
    'We provide full inspections to identify potential hazards and recommend the best course of action during any free estimation visit.',
    'We prefer the actions that prevent problems and promote long-term tree health before problems arise.',
    'We will be there in an emergency.',
    'We are a licensed and insured ISA Certified Arborist service promoting beauty in Golden, CO and the surrounding area.',
  ].join(' '),
  gallery: 'Rob is a very good climber. It was amazing to watch how he pruned my apple tree lowering every limb on ropes.  --- Raul Hernandez',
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
