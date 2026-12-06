---
layout: page
title: Cheltenham Open Data Press Pack
permalink: /press
description: "Press pack for Cheltenham Open Data — boilerplate, key facts, story angles, quotes and contact details for journalists and media."
type: "cod"
seo: "Cheltenham Open Data press pack, media kit, boilerplate and contact for Cheltenham and Gloucestershire local data."
---

Everything a journalist, blogger or broadcaster needs to write about Cheltenham Open Data. Feel free to quote anything on this page without asking. If you need something that isn't here, [get in touch](/contact).

## In One Line

Cheltenham Open Data is a free, independent hub that pulls public data about Cheltenham and Gloucestershire into one place — fuel prices, crime figures, flood alerts, food banks, GPs, planning, local news and weather to name just a few.

## Boilerplate (Copy and Paste)

### Short (≈25 Words)

> Cheltenham Open Data is a free, independent site bringing together public data for Cheltenham and Gloucestershire — from fuel prices and crime figures to flood alerts, food banks and local news.

### Medium (≈60 Words)

> Cheltenham Open Data is a free, independent site that collects public and open data about Cheltenham and Gloucestershire and presents it in one clear, accessible place. It covers fuel prices, crime figures, flood warnings, food bank needs, GP and pharmacy details, planning applications, recycling, schools, local news and a 10-day weather forecast — all sourced from official providers and updated regularly.

## Key Facts

- **What it is:** A free local open-data hub for Cheltenham and Gloucestershire.
- **Cost to use:** Free, with no paywall.
- **Launched:** August 2026
- **Run by:**  Mat Benfield, an independent resident and developer — [thechels.uk](https://thechels.uk).
- **Funding:** Independent and self-funded, supported by local sponsors, hyper-relevant affiliate links and [Ko-fi](https://ko-fi.com/thechelsuk).
- **Site:** <https://cheltenham-od.uk>

## What We Cover

{% include site-figures.html %}
Live and regularly updated data in six topics:

{% for g in site.navigation_groups %}

- **[{{ g.name }}]({{ g.url }})**: {% for p in g.pages %}{{ p.name }}{% unless forloop.last %}, {% endunless %}{% endfor %}.

{% endfor %}

Plus [guides](/guides), a weekly [newsletter](/newsletter), [feeds](/feeds) and our own [analysis](/news) of the data.

## Story Angles

A few ways to frame a piece:

- **Cost of living** — free, at-a-glance local fuel prices and house prices.
- **Community resilience** — real-time flood warnings, air quality, security, and live food bank needs lists.
- **Civic transparency** — planning applications and crime data made readable for residents.
- **Independent, local tech** — a self-funded project putting open data to work for one town.

{% assign findings = site.posts | where_exp: "post", "post.finding" %}
{% if findings.size > 0 %}

## Latest Findings

Our own analysis of the data, each with a quotable figure, a chart you can embed and the data as a CSV.

{% for post in findings limit: 8 %}

- **[{{ post.title }}]({{ post.url }})** ({{ post.date | date: "%Y-%m-%d" }}): {{ post.finding.quote }}

{% endfor %}

{% endif %}

## Quotes You Can Use

> "The idea is simple: local data for local people. That is, using data that already exists about Cheltenham and Gloucestershire, and some curation and some developer magic and put it somewhere residents can actually use it — free, in one place." — Mat Benfield, Cheltenham Open Data

_(Happy to provide a tailored quote for your story — just [ask](/contact).)_

## Facts & Figures

- Over {{ pages_over }} pages, made up of key data pages and individual record pages
- {{ site.posts | size }} news posts, including {{ findings | size }} analyses of local data
- {{ site.data.sources | size }} data sources, most of them openly licensed
- {{ site.feeds | size }} free feeds, including an [all-in-one alerts feed](/feeds/alerts.xml)
- Data updated from every five minutes to once a month, in line with each source
- The town's headline figures are on [Cheltenham in Numbers](/cheltenham-in-numbers)

## Follow & Feeds

### Social Media

- Bluesky: [@cheltenham-od.uk]({{ site.social.bluesky }})
- Mastodon: [@CheltenhamOD]({{ site.social.mastodon }})
- Threads: [@cheltenhamod]({{ site.social.threads }})
- Instagram: [@cheltenhamod]({{ site.social.instagram }})
- LinkedIn: [Cheltenham Open Data]({{ site.social.linkedin }})
- Nextdoor: [Cheltenham Open Data]({{ site.social.nextdoor }})
- Newsletter: [/newsletter](/newsletter)

### Feeds

Subscribe in any RSS or feed reader. These are the main ones; every feed we publish is on the [feeds page](/feeds).

{% assign key_feeds = site.feeds | where: "key", true %}
{% for feed in key_feeds %}

- {{ feed.name }}: [{{ feed.link }}]({{ feed.link }}){% if feed.rss %} (RSS 2.0: [{{ feed.rss }}]({{ feed.rss }})){% endif %}

{% endfor %}

## Logo & Brand Assets

- [Logo — colour, SVG](/assets/press/cheltenham-open-data-logo-ca3393.svg)
- [Logo — colour, PNG](/assets/press/cheltenham-open-data-logo-ca3393-3x.png)
- [Logo — white, SVG](/assets/press/cheltenham-open-data-logo-ffffff.svg)
- [Logo — white, PNG](/assets/press/cheltenham-open-data-logo-ffffff-3x.png)
- [Logo — colour on white, JPG](/assets/press/cheltenham-open-data-logo-ca3393-onwhite.jpg)
- [Download everything (.zip)](/assets/press/press-pack.zip)

_Please don't alter the logo's colours or proportions._

## Data & Licensing

Site, content, code and compilation &copy; Cheltenham Open Data. Underlying data &copy; respective providers, used under licence. No liability is accepted for data accuracy. Please credit "Cheltenham Open Data" and link to <https://cheltenham-od.uk> where possible.

## Cite This Site

Researchers, students and journalists can cite Cheltenham Open Data with its permanent DOI, which always points to the latest archived version of the site and its data scripts:

Benfield, M. (2026). _Cheltenham Open Data_. Zenodo. <https://doi.org/10.5281/zenodo.24066076>

## Contact

For interviews, comment or media enquiries:

- Cheltenham Open Data
- [Contact form](/contact)
