# frozen_string_literal: true

require "json"

# Jekyll 4.4 reads every _data file that isn't CSV or TSV through SafeYAML,
# JSON included. YAML is a superset of JSON so the result is the same, but
# SafeYAML is about ten times slower: ~5 seconds of every build on this
# site's 970 JSON files. Parse .json with Ruby's JSON parser instead.
module FastJsonData
  def read_data_file(path)
    return super unless File.extname(path).casecmp?(".json")

    Jekyll.logger.debug "Reading:", path.sub(@source_dir, "")
    JSON.parse(File.read(path, encoding: "UTF-8"))
  end
end

Jekyll::DataReader.prepend(FastJsonData)
