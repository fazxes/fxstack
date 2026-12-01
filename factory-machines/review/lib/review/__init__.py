"""review: reviews one change as an exam, one area of sub-topics at a time.

The agent answers each sub-topic with proof. The script decides which sub-topics
apply, runs the commands the agent asks for and records their results, checks
every answer's proof before it hands out the next area, and writes the report
and the verdict. Everything it needs is in this folder; everything it writes
goes to ~/.review.
"""

MACHINE = "review"
STATE_VERSION = 3
