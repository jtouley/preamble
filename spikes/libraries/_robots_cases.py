"""(name, RFC 9309 section, robots.txt, {path: should it be allowed})."""

AGENT = "RegistryCoffeeBot"  # the one token coffeedata answers to
HOST = "https://shop.example"


def star(*rules: str) -> str:
    return "".join(f"{line}\n" for line in ("User-agent: *", *rules))


CASES = (
    ("longest_match_wins", "2.2.2", star("Disallow: /a", "Allow: /a/b"),
     {"/a/b/c": True, "/a/x": False}),
    ("longest_disallow_wins", "2.2.2", star("Allow: /", "Disallow: /x"), {"/x/1": False}),
    ("tie_goes_to_allow", "2.2.2", star("Disallow: /p", "Allow: /p"), {"/p": True}),
    ("star_wildcard", "2.2.3", star("Disallow: /*.pdf"), {"/a/b.pdf": False, "/a/b.txt": True}),
    ("dollar_anchor", "2.2.3", star("Disallow: /a$"), {"/a": False, "/a/b": True}),
    ("encoded_star_and_dollar", "2.2.3",
     star("Disallow: /path/file-with-a-%2A.html", "Disallow: /path/foo-%24"),
     {"/path/file-with-a-*.html": False, "/path/foo-$": False, "/path/file-with-a-b.html": True}),
    ("non_ascii_pattern", "2.2.2", star("Disallow: /foo/bar/\u30c4"),
     {"/foo/bar/%E3%83%84": False}),
    ("encoded_unreserved", "2.2.2", star("Disallow: /%7Ejoe"), {"/~joe": False}),
    ("hex_case", "2.2.2", star("Disallow: /a%3cd"), {"/a%3Cd": False}),
    ("encoded_slash_is_not_slash", "2.2.2", star("Disallow: /a%2Fb"), {"/a/b": True}),
    ("byte_order_mark", "2.3 (UTF-8; a BOM is not mentioned)", "\ufeff" + star("Disallow: /x"),
     {"/x": False}),
    ("groups_for_one_agent_merge", "2.2.1",
     f"User-agent: {AGENT}\nDisallow: /one\n\nUser-agent: other\nDisallow: /o\n\n"
     f"User-agent: {AGENT}\nDisallow: /two\n",
     {"/one": False, "/two": False, "/o": True}),
    ("own_group_replaces_star", "2.2.1",
     f"User-agent: *\nDisallow: /\n\nUser-agent: {AGENT}\nDisallow: /x\n",
     {"/y": True, "/x": False}),
    ("token_case_insensitive", "2.2.1", f"User-agent: {AGENT.upper()}\nDisallow: /x\n",
     {"/x": False}),
    ("part_of_a_token_is_another_agent", "2.2.1",
     "User-agent: Bot\nDisallow: /\n\nUser-agent: *\nDisallow: /p\n", {"/q": True, "/p": False}),
    ("blank_line_inside_group", "2.2 (ABNF allows empty lines)",
     "User-agent: *\n\nDisallow: /x\n", {"/x": False}),
    ("other_record_keeps_group", "2.2.4",
     f"User-agent: {AGENT}\nSitemap: https://shop.example/s.xml\nUser-agent: other\n"
     "Disallow: /x\n", {"/x": False}),
    ("empty_disallow", "2.2 (empty-pattern)", star("Disallow:"), {"/anything": True}),
    ("query_with_wildcard", "2.2.2, 2.2.3", star("Disallow: /*?session="),
     {"/p?session=1": False, "/p?page=1": True}),
    ("query_literal", "2.2.2", star("Disallow: /p?a=1"), {"/p?a=1": False, "/p?a=2": True}),
    ("robots_txt_always_allowed", "2.2.2", star("Disallow: /"), {"/robots.txt": True}),
)  # fmt: skip
