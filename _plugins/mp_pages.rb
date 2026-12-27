# frozen_string_literal: true

module MpPages
  HUB = "/cheltenham-politics"
  SEO_LIMIT = 160
  TITLE_LIMIT = 60

  module_function

  def fit(options, limit)
    options.find { |text| text.length <= limit } || options.last
  end

  def details(profile)
    name = profile["name"]
    {
      "layout" => "about-info/mp",
      "mp" => profile["slug"],
      "title" => "#{name} MP: Votes, Questions and Costs",
      "seo_title" => fit(["#{name} MP: Voting Record, Questions and Costs", "#{name} MP: Voting Record", name], TITLE_LIMIT),
      "seo" => fit(["How #{name} votes as MP for Cheltenham: voting record, written questions, staffing and business costs, roles and registered interests.",
                    "#{name}'s record as MP for Cheltenham: votes, questions, costs and interests."], SEO_LIMIT),
      "description" => "How #{name} #{profile['to'] ? 'voted' : 'votes'} as MP for Cheltenham, with questions, costs, roles and registered interests.",
      "permalink" => "#{HUB}/#{profile['slug']}",
      "parent" => HUB,
      "type" => "about",
      "schema" => "mp",
    }
  end

  def votes_details(profile)
    name = profile["name"]
    {
      "layout" => "about-info/mp-votes",
      "mp" => profile["slug"],
      "title" => "#{name} MP: Votes by Topic",
      "seo_title" => fit(["How #{name} MP Votes on Bills, by Topic", "#{name} MP: Votes by Topic", name], TITLE_LIMIT),
      "seo" => fit(["How #{name}, MP for Cheltenham, voted on bills in Parliament, by topic: benefits, crime, immigration, tax, housing, health and more.",
                    "How #{name}, MP for Cheltenham, voted on bills in Parliament, by topic."], SEO_LIMIT),
      "description" => "How #{name} voted on bills in the House of Commons, topic by topic.",
      "permalink" => "#{HUB}/#{profile['slug']}/votes",
      "parent" => "#{HUB}/#{profile['slug']}",
      "type" => "about",
      "schema" => "mp-votes",
    }
  end

  class Generator < Jekyll::Generator
    safe true
    priority :normal

    def generate(site)
      (site.data["mps"] || {}).each_value do |profile|
        page = Jekyll::PageWithoutAFile.new(site, site.source, HUB.delete_prefix("/"), "#{profile['slug']}.html")
        page.data.merge!(MpPages.details(profile))
        unless profile["to"]
          page.data.merge!("section" => "About & Info", "subgroup" => "Politics & Economy",
                           "nav_title" => "#{profile['name']} MP")
        end
        site.pages << page

        votes = Jekyll::PageWithoutAFile.new(site, site.source, "#{HUB.delete_prefix('/')}/#{profile['slug']}", "votes.html")
        votes.data.merge!(MpPages.votes_details(profile))
        site.pages << votes
      end
    end
  end
end
