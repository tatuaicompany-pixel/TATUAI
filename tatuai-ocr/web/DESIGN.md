---
name: Premium OCR System
colors:
  surface: '#f8f9ff'
  surface-dim: '#d0dbed'
  surface-bright: '#f8f9ff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#eff4ff'
  surface-container: '#e6eeff'
  surface-container-high: '#dee9fc'
  surface-container-highest: '#d9e3f6'
  on-surface: '#121c2a'
  on-surface-variant: '#414754'
  inverse-surface: '#27313f'
  inverse-on-surface: '#ebf1ff'
  outline: '#717786'
  outline-variant: '#c0c6d6'
  surface-tint: '#005db8'
  primary: '#005ab3'
  on-primary: '#ffffff'
  primary-container: '#0073e1'
  on-primary-container: '#fefcff'
  inverse-primary: '#aac7ff'
  secondary: '#0061a7'
  on-secondary: '#ffffff'
  secondary-container: '#319cfe'
  on-secondary-container: '#00325b'
  tertiary: '#146092'
  on-tertiary: '#ffffff'
  tertiary-container: '#3879ad'
  on-tertiary-container: '#fdfcff'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#d6e3ff'
  primary-fixed-dim: '#aac7ff'
  on-primary-fixed: '#001b3e'
  on-primary-fixed-variant: '#00468d'
  secondary-fixed: '#d2e4ff'
  secondary-fixed-dim: '#a1c9ff'
  on-secondary-fixed: '#001c37'
  on-secondary-fixed-variant: '#00487f'
  tertiary-fixed: '#cde5ff'
  tertiary-fixed-dim: '#95ccff'
  on-tertiary-fixed: '#001d32'
  on-tertiary-fixed-variant: '#004a75'
  background: '#f8f9ff'
  on-background: '#121c2a'
  surface-variant: '#d9e3f6'
typography:
  headline-xl:
    fontFamily: Manrope
    fontSize: 40px
    fontWeight: '800'
    lineHeight: 48px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Manrope
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 40px
    letterSpacing: -0.01em
  headline-md:
    fontFamily: Manrope
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
  headline-sm:
    fontFamily: Manrope
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 28px
  body-lg:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '400'
    lineHeight: 28px
  body-md:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
  body-sm:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  label-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '600'
    lineHeight: 16px
  label-sm:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
  code-md:
    fontFamily: JetBrains Mono
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  headline-lg-mobile:
    fontFamily: Manrope
    fontSize: 28px
    fontWeight: '700'
    lineHeight: 36px
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  container-max-width: 1440px
  sidebar-width: 280px
  grid-columns: '12'
  gutter: 24px
  margin-desktop: 32px
  margin-mobile: 16px
  stack-sm: 8px
  stack-md: 16px
  stack-lg: 24px
---

## Brand & Style

This design system is built for a premium, high-performance SaaS environment focused on optical character recognition (OCR) and document intelligence. The brand personality is **precise, reliable, and sophisticated**, bridging the gap between complex enterprise utility and a modern, accessible user experience.

The visual style is a fusion of **Corporate Modern** and **Soft Glassmorphism**. It utilizes a clean, airy layout with ample whitespace to reduce cognitive load during data-heavy tasks. Subtle translucent layers and diffused background blurs provide a sense of depth and technical "lightness," while high-conformance grids and structured typography ensure the professional rigor expected in an AI-driven tool. The emotional response should be one of "effortless accuracy."

## Colors

The palette is centered around a "Tech-Blue" spectrum, symbolizing clarity and digital intelligence. 

- **Primary & Secondary Blues:** Used for primary actions, focus states, and brand-critical identifiers. 
- **Light & Extra Light Blue:** Applied to backgrounds, hover states, and subtle accents to maintain a monochromatic harmony without overwhelming the user.
- **Surface & Background:** A distinct separation between the off-white background (`#F6F8FC`) and pure white surfaces (`#FFFFFF`) creates a natural layering effect.
- **Text:** Primary text uses a deep navy-slate for optimal readability, while secondary text is reserved for metadata and placeholder descriptions.

## Typography

The typographic system utilizes **Manrope** for headlines to provide a modern, balanced character with slightly more personality. **Inter** is the workhorse for all UI and body elements, chosen for its exceptional legibility in technical SaaS environments. **JetBrains Mono** is strictly reserved for OCR output data, code snippets, and technical metadata to signify "raw" information.

Hierarchies are strictly enforced through weight. Medium and Semi-bold weights (500/600) are preferred for navigation and button labels, while Light (300) is used sparingly for large, decorative display text.

## Layout & Spacing

The system follows a **Fluid Grid** model with a sidebar-centric navigation layout. 
- **Desktop:** A fixed 280px sidebar on the left, with the main content area expanding fluidly. Content within the main area should follow a 12-column grid.
- **Tablet:** Sidebar collapses into a drawer. Gutters reduce to 16px.
- **Mobile:** Single column layout. 16px side margins. 

The vertical rhythm is based on a **4px baseline**, with standard component heights (e.g., Search Bar at 52px) used to maintain consistency. White space is used intentionally to separate functional zones (e.g., separating the document viewer from the tool palette).

## Elevation & Depth

Visual hierarchy is managed through **Tonal Layering** and **Soft Shadows**. 

1. **Base Layer:** The `#F6F8FC` background acts as the canvas.
2. **Surface Layer:** Cards and the main sidebar sit on the base layer, defined by a 1px `#E8EEF7` border.
3. **Elevated State (Rest):** Standard cards use a soft, diffused shadow (`0 8px 32px rgba(15,23,42,0.08)`) to appear slightly lifted.
4. **Interactive State (Hover/Focus):** Primary interactive elements (like active cards or buttons) use a tinted shadow (`0 12px 36px rgba(11,132,255,0.16)`) to provide feedback.
5. **Glassmorphism:** Overlays and modals utilize a `backdrop-filter: blur(12px)` with a semi-transparent white background to maintain context of the underlying data.

## Shapes

The shape language is generous and approachable, using high border radii to soften the industrial nature of OCR technology.
- **Main Containers:** Use 24px for large application shells.
- **Cards:** Use 20px for content blocks and data modules.
- **Standard UI Elements:** 18px for inputs and standard containers.
- **Buttons:** 16px to maintain a distinct, clickable appearance.
- **Search & Chips:** Pill-shaped (9999px) to signify high interactivity and searchability.

## Components

- **Sidebar:** 280px wide. Background: `#FFFFFF`. Right-side border only. Active states should use a subtle Primary Blue left-accent or a background tint of `#EAF5FF`.
- **Search Bar:** 52px height, pill-shaped, `#FFFFFF` background with 1px border. Iconography should be centered vertically with `#667085` color.
- **Buttons:** 
    - *Primary:* Solid `#0B84FF` with white text. 16px radius. 
    - *Ghost:* No background, 1px Primary Blue border or no border (text-only) for secondary actions.
- **Cards:** 20px radius, `#FFFFFF` surface, 1px border. Used for "Recent Files" and "Tools" modules.
- **Upload Areas:** Large containers with a 2px dashed border in `#B9D8FF`. Background should be a very light tint of the primary color.
- **Status Indicators:** Small dots or subtle pills (e.g., "98% Accuracy") using `#22C55E` for success states.
- **Input Fields:** 18px radius, `#FFFFFF` background, 1px border that shifts to Primary Blue on focus.