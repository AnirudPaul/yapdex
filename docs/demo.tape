# docs/demo.tape — generates docs/demo.gif
# Render with: vhs docs/demo.tape
Output docs/demo.gif

Set Theme "Catppuccin Mocha"
Set FontSize 14
Set Width 1100
Set Height 620
Set Padding 18
Set TypingSpeed 35ms

Type "# yapdex vs grep — same question, same model, same machine."
Enter
Sleep 500ms

Type "# Question: Where is `full_reindex` defined?"
Enter
Sleep 700ms

Type "python -m yapdex bench --runners grep --questions-dir benchmarks/questions --yapdex-self ."
Enter
Sleep 8s

Type "python -m yapdex bench --runners yapdex --questions-dir benchmarks/questions --yapdex-self ."
Enter
Sleep 8s

Type "cat benchmarks/results/$(ls -t benchmarks/results | head -1)"
Enter
Sleep 4s