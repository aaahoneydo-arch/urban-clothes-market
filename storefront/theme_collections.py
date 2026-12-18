"""Theme collection landing pages for the shared storefront generator.

Drop-in module for storefront/build.py. It adds cross-cutting, search-led
collection pages (Dog Lovers, Cat Lovers, Family & Matching, Loyalty &
Tattoo-Style, Funny, Gifts Under $25, New This Week) on top of the existing
garment/audience department pages, without touching the verified catalog:
every card is rendered from a design/item already in merch.json.gz (or the
Spreadshop new-designs list) through the Store's own card renderers, so
checkout links, prices and images are exactly the seller-verified ones.
No SKUs, prices or product URLs are invented here.

Definitions live in theme-collections.json next to this file so keywords
and copy can be edited without code changes.

Integration (see PATCH.md in the ucm-fix change set):
  * Store.build() calls build_theme_collections(self) before
    self.shop_new_page() / self.trust_pages().
  * Store.home() inserts homepage_tile_row(self) above the department
    directory shelf (urban) and into the sections list (jason).
  * render_page() gains a ('/collections/', 'Collections') nav item.
  * The all_cats sort in build() uses pets_first_key() for the
    'accessories' department so pet-lover designs lead the Pets page.
Pages are written through Store.page(), so they are added to the sitemap
automatically (index=True) and checked by check.py like every other page.
Because the builder writes these pages into the staging output before
legacy.install() runs, the legacy '/collections/* -> /merch/' redirect
materialisation skips them (they are already in its `existing` set).
"""
import html
import json
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent
CONFIG = SRC / 'theme-collections.json'
# Merchandise collection pages canonicalise to Urban Clothes Market, the
# same way build() canonicalises the /merch/ department pages when the
# target is the Jason TV hub.
URBAN_ORIGIN = 'https://urbanclothesmarket.com'

esc = lambda s: html.escape(str(s), quote=True)


def load_config():
    return json.loads(CONFIG.read_text(encoding='utf-8'))


def _rx(patterns):
    return [re.compile(p, re.I) for p in patterns]


def design_matches(design, spec):
    """True when a catalog design belongs in a collection.

    Matches on the design title plus its seller description. A spec with
    no match_any patterns matches everything (price/source collections
    filter elsewhere).
    """
    patterns = spec.get('match_any') or []
    if not patterns:
        return True
    text = (design.get('design') or '') + ' ' + (design.get('description') or '')
    return any(rx.search(text) for rx in _rx(patterns))


def _type_rank(type_name, order):
    t = (type_name or '').lower()
    for i, key in enumerate(order):
        if key in t:
            return i
    return len(order)


def choose_items(store, spec, config):
    """Pick one seller item per matching design, price-ladder style.

    The featured item for each design is its lowest-ladder-rank item
    (stickers/mugs/bandanas/tees before hoodies), cheapest first on ties,
    so a collection page never leads with the $52.99 hoodie version when
    the same design exists on a mug or a tee. Designs named in the spec's
    `boost` list lead the page; the rest follow ladder rank then price.
    Returns a list of (design, item) pairs.
    """
    order = config.get('price_ladder_type_order') or []
    boost_rx = _rx(spec.get('boost') or [])
    price_cap = spec.get('price_max_exclusive')
    prefer_rx = _rx(spec.get('prefer_types') or [])
    chosen = []
    for g in store.designs:
        if not design_matches(g, spec):
            continue
        items = list(g.get('items') or [])
        if price_cap is not None:
            items = [o for o in items if float(o['price']) < float(price_cap)]
        if not items:
            continue

        def item_key(o):
            rank = _type_rank(o['type'], order)
            if prefer_rx and not any(rx.search(o['type'].lower()) for rx in prefer_rx):
                rank += len(order)
            photographed = 0 if (o.get('image') or o['sku'] == g.get('primary')) else 1
            return (rank, photographed, float(o['price']))

        best = min(items, key=item_key)
        title = g.get('design') or ''
        boosted = 0 if any(rx.search(title) for rx in boost_rx) else 1
        chosen.append((boosted, _type_rank(best['type'], order), float(best['price']), title.lower(), g, best))
    chosen.sort(key=lambda z: z[:4])
    limit = int(spec.get('max_items') or 48)
    return [(g, o) for *_head, g, o in chosen[:limit]]


def pets_first_key(store, pair):
    """Sort key for the 'accessories' (Bandanas, Socks & Pets) page 1.

    Pet-lover designs lead; political/campaign designs are demoted out of
    the leading picks. Nothing is removed: demoted items still appear on
    later pages, in their design pages and in search. Use in build()'s
    all_cats loop in place of the default sort for this one department.
    """
    config = load_config()
    fix = config.get('pets_page_fix') or {}
    demote_rx = _rx(fix.get('demote_patterns') or [])
    boost_rx = _rx(fix.get('boost_patterns') or [])
    g, o = pair
    title = g.get('design') or ''
    if any(rx.search(title) for rx in demote_rx):
        group = 2
    elif any(rx.search(title) for rx in boost_rx):
        group = 0
    else:
        group = 1
    return (group, o['sku'] not in store.detail_items, o['sku'] != g['primary'], g['design'], o['type'])


def collection_path(spec):
    return '/collections/' + spec['slug'] + '/'


def homepage_tile_row(store, config=None):
    """'Shop by what you love' tile row for the homepage.

    Same dept-tile markup/classes as the existing Shop by Category shelf,
    so no CSS changes are needed.
    """
    config = config or load_config()
    tiles = []
    for spec in config['collections']:
        tiles.append(
            '<a class="dept-tile" href="' + esc(store.url(collection_path(spec))) + '">'
            '<strong>' + esc(spec['nav_label']) + '</strong><span>Shop the collection \u2192</span></a>'
        )
    tiles.append(
        '<a class="dept-tile" href="' + esc(store.url('/merch/accessories/')) + '">'
        '<strong>Bandanas, Socks &amp; Pets</strong><span>Gear for pets and their people \u2192</span></a>'
    )
    return store.shelf(
        config.get('homepage_tile_row_title') or 'Shop by what you love',
        '<div class="dept-grid">' + ''.join(tiles) + '</div>',
        '/collections/', 'All collections \u2192', 'deferred-section',
    )


def _cross_links(store, config, current_slug):
    links = []
    for spec in config['collections']:
        if spec['slug'] == current_slug:
            continue
        links.append(store.link(collection_path(spec), spec['nav_label'], 'pill'))
    links.append(store.link('/merch/', 'All products', 'pill'))
    return '<nav class="filters" aria-label="More collections">' + ''.join(links) + '</nav>'


def build_theme_collections(store, config=None):
    """Generate the collection index page and one page per collection.

    Call from Store.build() after the department pages are queued and
    before self.shop_new_page(). Sets store.theme_collections to the list
    of (path, nav_label) for nav/homepage use.
    """
    config = config or load_config()
    specs = config['collections']
    store.theme_collections = [(collection_path(s), s['nav_label']) for s in specs]
    canon = (lambda p: URBAN_ORIGIN + p) if getattr(store, 'target', 'urban') == 'jason' else (lambda p: None)

    # Index page: /collections/
    tiles = []
    for spec in specs:
        tiles.append(
            '<a class="dept-tile" href="' + esc(store.url(collection_path(spec))) + '">'
            '<strong>' + esc(spec['nav_label']) + '</strong><span>' + esc(spec['h1']) + ' \u2192</span></a>'
        )
    index_body = (
        store.heading('Shop by collection', 'Browse Urban Clothes Market by what you love: dogs, cats, family, loyalty, funny gifts and new designs, across every product type.')
        + '<div class="dept-grid">' + ''.join(tiles) + '</div>'
        + _cross_links(store, config, '')
    )
    store.page('/collections/', 'Collections: Dog Lovers, Cat Lovers, Family, Loyalty, Funny & Gifts Under $25',
               'Shop Urban Clothes Market by theme: dog lover gifts, cat lover gifts, family matching shirts, loyalty and tattoo-style streetwear, funny gifts and gifts under $25.',
               index_body, canonical=canon('/collections/'))

    for spec in specs:
        path = collection_path(spec)
        if spec.get('source') == 'shop_new':
            # New This Week is fed by the same Spreadshop new-designs list
            # as /merch/new/; cards link straight to the Spreadshop offers.
            if not store.shop_new:
                continue
            cards = ''.join(store.shopcard(d) for d in store.shop_new[: int(spec.get('max_items') or 48)])
            body = (
                store.heading(spec['h1'], spec['intro'])
                + '<div class="cards collection-grid">' + cards + '</div>'
                + '<div class="actions">' + store.link('/merch/new/', 'All new designs \u2192', 'btn') + '</div>'
                + _cross_links(store, config, spec['slug'])
            )
            store.page(path, spec['title'], spec['meta_description'], body, canonical=canon(path), img=store.shop_new[0]['image'])
            continue

        pairs = choose_items(store, spec, config)
        if not pairs:
            continue
        cards = store.cards(pairs, lambda z: store.designcard(z[0], z[1]))
        body = (
            store.heading(spec['h1'], spec['intro'])
            + cards
            + '<p class="muted">Prices are the seller prices for the exact product shown. Open any design to compare every style, size and color the seller offers.</p>'
            + _cross_links(store, config, spec['slug'])
        )
        first_image = pairs[0][0].get('image')
        store.page(path, spec['title'], spec['meta_description'], body, canonical=canon(path), img=first_image)
    return store.theme_collections
