# 🌙 Build Your Morning: Oura Sleep Quiz

**A sleep quiz built in Claude Code that turns curious people into email subscribers.**

**Take it:** https://ajg421-cmyk.github.io/oura-ai-projects/sleep-quiz/
**Skip to a sample result:** https://ajg421-cmyk.github.io/oura-ai-projects/sleep-quiz/#demo

## The idea

Most people curious about Oura don't own a ring yet. The quiz gives them a taste of what the ring does: five quick questions about last night, then a personal plan for today, with an email sign-up for "the next seven mornings."

## How it works

- **5 questions, about a minute:** bedtime, how you woke up, night wakings, anything late (caffeine, alcohol, a late meal) and yesterday's movement. The screens darken like a night sky as you go.
- **Scoring:** answers add up to one of three readiness levels: *Ready to push*, *Steady* or *Ease in*.
- **Your plan:** the two biggest reasons behind your score, plus one action each for morning, afternoon and evening.
- **The hook:** "What your answers couldn't tell us" shows what only the ring measures (heart rate variability, resting heart rate, body temperature), which leads into the sign-up.

## Details I cared about

- An email link on the first screen of the result, added after testing showed the sign-up sat too far down
- Accessible contrast, keyboard focus states and reduced-motion support
- Analytics events (start, answer, brief view, email submit) ready to connect to a real tool
- Honest about being a prototype: nothing is sent or stored, and it says so

## Files

`index.html`: one self-contained page (HTML, CSS and JavaScript, no frameworks).

*Student class prototype. Not affiliated with or endorsed by Oura. Not medical advice.*
