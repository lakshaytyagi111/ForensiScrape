# Skill: forum structure

A thread page repeats one block per post. Each block holds the author, the date and the text. In the outline, look for an
element that occurs several times ("... 8 more like this") and has a different name inside each time.

- `post`: the repeated block that contains author AND text. Not the text alone, not the whole list.
- `username`: inside `post`, the element with only the name. Not the rank ("Member", "Admin"), not the number of posts.
- `date`: inside `post`, the element with the time of writing. Empty if there is none.

`username` and `date` are searched inside `post`, so do not repeat the post's selector in them.
Only tags, classes, ids, spaces and `>` are allowed: `div.post`, `td.author > a`. No `:` and no brackets.
Leave out names that change per post, such as `#p1234`.

Common software: phpBB (`div.post`, `.username`), XenForo (`article.message`), MyBB (`div.post`, `.author_information`),
SMF (`div.post_wrapper`, `.poster`), vBulletin (`li.postbit`). Many onion forums are home-made, then trust only the outline.
