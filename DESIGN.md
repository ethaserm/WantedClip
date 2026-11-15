# Design

A calm, light, minimal tool. Restrained colour: neutrals do the work, one accent marks actions, selection and focus.

## Tokens
- Page `#F7F6F3`, surface `#FFFFFF`, inset/track `#EFEDE8`, hairline `#E4E1DA`, strong border `#CFCAC0`.
- Text `#1C1B19`, muted `#6B665E` (4.5:1 or better on white and on the page colour).
- Accent `#E5601A` (fills, focus ring, progress, toggle on, the logo); accent text/links `#B84A0F`.
- Semantic: good `#1A7F4B`, warn `#8A5A00`, bad `#C4311F`, each with a very light tint for tag backgrounds.
- Primary button is ink (`#1C1B19`) with white text. Secondary is white with a hairline border.

## Shape and depth
- Radius 8px on controls, 12px on cards and modals. Borders are 1px hairlines. Shadows are small and soft (one for cards on hover, one for modals). No glow, no gradient, no blur.

## Type
- One family: Inter, then the system sans. Fixed scale: 12.5 / 14 / 15 / 18 / 22 / 30. Weight 600 for emphasis, 700 only for page titles. No gradient text, no all-caps eyebrows except the small field labels.

## Motion
- 150-200ms on colour, border and shadow only. Respect reduced motion. No entrance animations.

## Rules
- Accent only on actions, selection, focus and progress. Never decorative.
- Every control has default, hover, focus-visible, active, disabled. Focus is a 2px accent ring.
- Browser surfaces are themed: selection, caret, scrollbars, focus rings.
