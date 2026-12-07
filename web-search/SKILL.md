---
name: web-search
description: Search the web and read web pages with unire search and unire fetch. Use when you need current or outside facts you cannot get from the repo or know for sure - product specifications and dimensions, library or API documentation, error messages, release notes, prices, news.
---

# Web search add-on

When to use: the answer depends on something outside the repo that you are not sure of, or that may have changed since you learned it. Do not search for things you can read in the project or already know well.

## Tools

- `unire search "<query>"` - the top results: title, address and a short snippet from each.
- `unire fetch <address>` - one web page (an `http://` or `https://` address) as text.

Both are answered by Unire while you run, so a call can take several seconds. Search is not a source: read the page before you rely on it.

## How to work

1. Search with a short, specific query: the product or library name, the exact error text in quotes, the version. If the results are off, change the words and search again instead of repeating the query.
2. Pick the most authoritative result (the maker's own page, the official documentation, the project's repository) and `unire fetch` it. Snippets are often cut or out of date.
3. Pages are cut at a length limit and say where; if the part you need is missing, fetch a more specific address (a subpage or a section of the site) rather than the same one again.
4. Take the facts from the page and say where they came from: give the address in your answer, and say when two sources disagree or you could not confirm something.

## Limits

- A page that only shows its content after JavaScript runs may come back thin or empty. Try another source for the same fact.
- Pages on a private network (home addresses such as 192.168.x.x, localhost) are refused unless the owner has listed them in the add-on's settings. Tell the owner if you need one.
- Only text and HTML pages are read. Pictures and files such as PDFs usually cannot be.
- If a call says web search is not set up, or that nothing answered, tell the owner what you could not look up and carry on without it. Do not make up an answer.
