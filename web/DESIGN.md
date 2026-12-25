# Design of the website

The site uses the shapes and the colors of the cards of the bot. Somebody who comes from Discord knows where they are.

1. **Idea.** A vault between two people. The vault is the only decoration, and it always shows something true: open, locked, or paying
2. **Colors.** They are variables at the top of `static/style.css`. Green is for what is locked, right or clickable. Amber is for what waits.
   Everything else is steel gray on the dark inside of the vault. No gradient outside of the shapes
3. **Texts.** Geist for everything, Geist Mono for amounts and step numbers. Both files are here, nothing is loaded from another site
4. **Parts.** One full button per screen area, the others are only an outline. A form field has its label above and what it does under it
5. **Layout.** 1200px at most, 1040px for the settings, 740px for long texts. The space between sections is bigger than inside them
6. **Depth.** Only two levels: the ground and the plates. A thin line, no shadow
7. **Motion.** The coins go through the vault, and the vault follows the steps when you scroll. Nothing else moves alone, nothing slides sideways.
   `prefers-reduced-motion` stops everything
8. **Rules.** Shapes come from `assets/kit.svg` and are never drawn again. No script and no style inside the pages: the security policy blocks them.
   Every page works without JavaScript, except the deal to play. Say the limits as clearly as the promises
9. **The deal to play.** `playDeal.py` makes the card with the same code as the bot, `cardHtml.py` draws it, `static/play.js` says what comes next.
   A change in a card of the bot is on the site too. The address and the QR code are examples that nobody can pay
10. **Phones.** Under 860px, one column, and the state of the server comes before its settings. Buttons and links are 44px high at least
