---
layout: safety-environment/blast-radius
title: "Cheltenham Nuclear Blast Radius: What Different Weapons Would Do"
seo_title: "Cheltenham Nuclear Blast Radius: Map of Blast Effects"
seo: "Map nuclear blast, fireball and burn rings around GCHQ in Cheltenham, from 1 kiloton to the 50 megaton Tsar Bomba, with what to expect in each ring."
permalink: /cheltenham-nuclear-blast-radius
description: "A map of what nuclear weapons of different sizes would do around GCHQ in Cheltenham, set off in the air or on the ground: how far the blast reaches, what to expect in each ring, and what happens after."
type: "environment"
---

## How Far a Nuclear Blast Would Reach

{% assign blast = site.data["blast-radius"] %}{% assign by_size = blast.weapons | sort: "yield_kt" %}{% assign smallest = by_size | first %}{% assign largest = by_size | last %}Choose one of {{ blast.weapons.size }} weapons on the map below, from {{ smallest.size }} to {{ largest.size }}, and see how far its effects would reach from GCHQ's site at Benhall, on the west side of Cheltenham. They include real explosions, from Little Boy, dropped on Hiroshima, to the Tsar Bomba, each set off in the air or on the ground as it was.

The rings run from the fireball, through severe blast, where concrete buildings are flattened, and heavy blast, where most houses are destroyed, to light blast, where windows break and flying glass injures people. For Little Boy, a ring also shows how far the heat would cause third-degree burns. The tables explain each ring, list the places inside them and compare the explosions by size. The map is an illustration of scale, not a forecast.
