---
layout: posts/posts
title: Cheltenham Open Data Maps Nuclear Blast Rings Around GCHQ
type: cod
description: A map of what nuclear weapons of different sizes, set off in the air or on the ground, would do around GCHQ in Cheltenham.
seo: "A new page maps nuclear blast rings around GCHQ in Cheltenham, from 1 kiloton to the 50 megaton Tsar Bomba, with what to expect in each ring and after."
date: 2026-12-01 06:45
---

{% assign blast = site.data["blast-radius"] %}{% assign small = blast.weapons | where: "id", "kt15-air" | first %}{% assign big = blast.weapons | where: "id", "mt1-air" | first %}{% assign small_heavy = small.radii | where: "ring", "heavy" | first %}{% assign small_light = small.radii | where: "ring", "light" | first %}{% assign big_heavy = big.radii | where: "ring", "heavy" | first %}{% assign big_light = big.radii | where: "ring", "light" | first %}{% assign by_size = blast.weapons | sort: "yield_kt" %}{% assign smallest = by_size | first %}{% assign largest = by_size | last %}Cheltenham Open Data has published a new [nuclear blast radius page](/cheltenham-nuclear-blast-radius). It maps how far the blast from {{ blast.weapons.size }} different nuclear weapons would reach from GCHQ's site at Benhall, from {{ smallest.size }} to {{ largest.size }}, and explains what to expect in each ring.

## What It Shows

- A map where you choose the weapon, from example sizes set off in the air or on the ground to real explosions such as Little Boy and the Tsar Bomba, with the view kept the same so the rings are easy to compare.
- Rings for the fireball, severe blast, where concrete buildings are flattened, heavy blast, where most houses are destroyed and most people are killed or injured, and light blast, where windows break and flying glass injures people, plus third-degree burns for Little Boy.
- Which places in and around Cheltenham fall inside each ring, with each one's distance from GCHQ.
- What happens after the blast: radioactive fallout, why it is heavier after a ground burst, and the advice to go in, stay in and tune in.

## FAQs

### How Far Does the Blast Reach?

- For {{ small.short }}, the Hiroshima bomb, heavy blast reaches {{ small_heavy.radius_km }} km and light blast {{ small_light.radius_km }} km. For a {{ big.size }} air burst, heavy blast reaches {{ big_heavy.radius_km }} km and light blast {{ big_light.radius_km }} km.{% assign largest_light = largest.radii | where: "ring", "light" | first %} For the {{ largest.short }}, light blast reaches {{ largest_light.radius_km }} km, beyond the edge of the map's starting view.

### Where Do the Distances Come From?

- From Glasstone and Dolan's *The Effects of Nuclear Weapons* (1977), cross-checked against the US Office of Technology Assessment's *The Effects of Nuclear War* (1979). Both are in the public domain. The page explains how the distances are scaled for each weapon.

### What Should I Do in a Radiation Emergency?

- Go in, stay in, tune in: go inside a safe building, stay in the middle of it, stay inside until you are told otherwise, and follow local radio, TV and trusted social media for updates. See [Cheltenham at Risk](/cheltenham-at-risk) for other emergencies.
