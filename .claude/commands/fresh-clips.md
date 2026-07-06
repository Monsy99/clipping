Generate a second batch of clip candidates for a source video that explores different emotional angles from the first batch.

If a filename was provided in $ARGUMENTS use it; otherwise ask the user.

Steps:
1. Run: `clipforge select {filename} --fresh`
   This reads the existing candidates.json, passes them to Claude as "already selected", and asks for new clips with different emotional angles: funny, shocking, heartwarming, controversial, educational, dramatic.

2. Show the fresh candidates in a table:
   | # | Score | Time | Hook |
   Along with their why_viral notes.

3. Compare with the original candidates — note any overlapping themes and highlight what's genuinely new.

4. Ask the user: "Which of these fresh clips do you want to use?"
   Options:
   a. All of them — replace the active candidates.json with the fresh batch
   b. Mix — let the user pick specific candidates by number; combine into a new candidates.json
   c. Keep original, discard fresh
   d. Try again with a different prompt

5. If the user picks (a) or (b):
   - Back up the original: rename candidates.json → candidates_original.json
   - Write the chosen candidates to candidates.json
   - Confirm: "Active set is now N clips. Run `clipforge reframe {filename}` to process them."
