# shell-code.awk: the simple commands of shell code that quotes (issues #384 to #386) or redirections
# (issues #378, #381 and #394) hide from the guard.
#
# Usage, from harness/guard only:  LC_ALL=C awk -f shell-code.awk   (the command text on stdin; a line
# that holds only \002 separates two texts that run on their own, the entries of a ctx_batch call)
#
# The guard's own views (`flat` and `quoted` in harness/guard) read the text once, without following
# the quotes inside quotes, so in `bash -c "git -C '/a;b' push -f"` or `git -C "$(cd "x"; pwd)" push -f`
# no view shows the whole command: one cuts it at the separator, the other sees one word. This reader
# follows the shell's own nesting, and reads again, with their own quotes:
#   - a substitution: `$(…)`, `<(…)`, `>(…)` and `…`, in double quotes, in `${…}` or bare;
#   - the words after `-c` of a shell (sh, bash, zsh, …, su, or a program held in a variable), and the
#     here-string or heredoc that feeds one;
#   - the words after a command that joins its arguments into shell code (`joins`, below).
#
# Output, only for commands that name a program of the guard's rules, each line once:
#   - each simple command that holds a redirection, at any level, without its redirections: the shell
#     takes them out of the words, wherever they stand (issues #378, #381 and #394). zsh reads `>! file`
#     as one redirection, and bash the `!` as the file, so such a command has a line for each;
#   - each simple command of the code above, as written;
#   - in all_commands mode, also ordinary top-level commands (Antigravity's missing deny rules);
#   - each one of the top level that holds a substitution of several words, or `${…}` with a blank, a
#     separator or quotes in it, or that follows a comment or a heredoc with a quote in it (the guard's
#     quote-aware view reads the others well).
# In a line \001 is a quoted blank, \003 stands for an empty quoted word, before a quoted word that
# starts with # and after a quoted number that a redirection follows, and \005 \006 \007 \016 \017 are a
# quoted ( ) ` < >, as in the guard's own views. The & or | of a redirection becomes a blank. A
# substitution leaves `$()`, or `<()` and `>()`, in the word that holds it, because its own commands
# have their own lines. The last line is \002 when the reading is complete, or \002long past a limit
# below; without either the reader failed. The guard denies past a limit and when the reader failed.
#
# The guard judges these lines beside its views, never instead of them, so a misreading here cannot
# lose a refusal. Not read: the other text of a heredoc (it is input, not code), code in another
# language, and code that a program other than the ones above hands to a shell.
#
# POSIX awk, for macOS, mawk and gawk, which must run within the guard's 10 s with everything else. Text
# is kept as arrays of tokens, because appending to a long string or cutting one takes quadratic time
# in some awks. A token is one character that the shell, a mark or this reader treats apart, or a run
# of the others; a character is one byte.

BEGIN {
  max_read = 400000   # characters read, over all levels of nesting (the guard accepts 200,000)
  max_lines = 500     # lines printed, each of which costs the guard about a millisecond
  max_level = 8       # levels of code in quotes
  # The programs whose words a rule of the guard reads (`view_lines` there also lists variables, which no
  # redirection hides). A rule on a new program needs it in both, and in ONE_PER_RULE of the tests.
  programs = "(^|[^A-Za-z0-9_.-])(git|gh|gate|dev|security|(issue-)?triage|cd|pushd)([ \t<>]|$)|git-prune|-release[.]py"
  max_open = 40       # substitutions and ${…} open at once
  # Programs that run the shell code in their arguments, joined with blanks, and programs that run the
  # program their arguments name. One blank stands between two names.
  joins = " eval ssh watch parallel trap "
  wrappers = " env sudo doas command builtin exec nohup nice ionice time timeout stdbuf setsid flock xargs find docker podman kubectl mise busybox chronic unbuffer "
  # Options with a separate operand in wrappers the policy matcher recognizes. Attached values are
  # already one word. Track these only in all_commands mode, where the program position matters.
  env_split_option = "^(-[i0v]*S|--split-string(=|$))"
  wrapper_values["env"] = " -u --unset -C --chdir "
  wrapper_values["timeout"] = " -s --signal -k --kill-after "
  wrapper_values["nice"] = " -n --adjustment "
  wrapper_values["stdbuf"] = " -i --input -o --output -e --error "
  wrapper_values["time"] = " -f --format -o --output "
  wrapper_values["exec"] = " -a "
  wrapper_values["sudo"] = " -u --user -g --group -h --host -p --prompt -C --close-from -D --chdir -R --chroot -r --role -t --type -T --command-timeout "
  wrapper_values["xargs"] = " -a --arg-file -d --delimiter -E -I -L -n --max-args -P --max-procs -s --max-chars "
  mark["("] = "\005"; mark[")"] = "\006"; mark["`"] = "\007"; mark["<"] = "\016"; mark[">"] = "\017"
  escape["a"] = 7; escape["b"] = 8; escape["e"] = 27; escape["E"] = 27; escape["f"] = 12
  escape["n"] = 10; escape["r"] = 13; escape["t"] = 9; escape["v"] = 11
  texts = 1; size[1] = 0; level[1] = 0; kind[1] = "code"
}

$0 == "\002" { texts++; size[texts] = 0; level[texts] = 0; kind[texts] = "code"; next }
{
  # Each character of the set becomes a token of its own, as the end of a line does.
  gsub(/[][ \t\r\f\v\\'"$`#(){}<>;&|=]/, "\n&\n")
  count = split($0, tokens, "\n")
  for (i = 1; i <= count; i++) if (tokens[i] != "") append(texts, tokens[i])
  append(texts, "\n")
}

END {
  # `texts` grows while the loop runs: each piece of code found in quotes is one more text.
  for (current = 1; current <= texts; current++) {
    at = 1
    if (level[current] > max_level) too_long()
    if (kind[current] == "code") commands(0)
    else double_quoted(++frames, "", 0)
  }
  print "\002"
}

function too_long() { print "\002long"; exit }

# The next token, without and with consuming it, and its first character alone.
function peek() { return (at <= size[current]) ? text[current, at] : "" }
function take(   token) {
  token = text[current, at++]
  characters_read += length(token)
  if (characters_read > max_read) too_long()
  return token
}
function take_character(   token) {
  token = text[current, at]
  if (length(token) == 1) return take()
  text[current, at] = substr(token, 2)
  characters_read++
  return substr(token, 1, 1)
}
function more() { return at <= size[current] }

# --- a frame: the simple command being read in one list of commands (its number is `f`) ---

# Adds a token to the line that is printed, and outside a redirection to the line without them (`rest`).
function show(f, c) {
  line[f, ++line_size[f]] = c
  if (redirection[f] != "") return
  rest[f, ++rest_size[f]] = c
  if (after_bang[f]) clobbered[f, rest_size[f]] = 1
  else if ((f, rest_size[f]) in clobbered) delete clobbered[f, rest_size[f]]
}
# Adds a token to the word as the shell reads it.
function keep(f, c) { word[f, ++word_size[f]] = c; if (c ~ /[ \t\n]/) word_blank[f] = 1 }
function bare(f, c) { show(f, c); keep(f, c) }
# A token that quotes or a backslash make text.
function literal(f, c) {
  if (word_size[f] == 0 && c == "#") show(f, "\003")
  if (c ~ /[ \t\n\r\f\v]/) show(f, "\001")
  else if (c in mark) show(f, mark[c])
  else show(f, c)
  keep(f, c)
}

# COUNT tokens of STORE of frame F, as a string, built from short pieces: `word`, `line`, `rest`, or
# `zsh`, which is `rest` without the files that zsh reads after `>!`.
function joined(store, f, count,   i, piece, result) {
  for (i = 1; i <= count; i++) {
    if (store == "zsh" && (f, i) in clobbered) continue
    piece = piece (store == "word" ? word[f, i] : store == "line" ? line[f, i] : rest[f, i])
    if (i % 256 == 0) { result = result piece; piece = "" }
  }
  return result piece
}

function append(t, token) { text[t, ++size[t]] = token }
function new_text(type) { texts++; size[texts] = 0; level[texts] = level[current] + 1; kind[texts] = type; return texts }

function word_to_text(f, t, from,   i) {
  for (i = from; i <= word_size[f]; i++) append(t, word[f, i])
}

function end_word(f,   value, name, here, program) {
  if (word_size[f] == 0 && !word_quoted[f]) return
  if (word_size[f] == 0) show(f, "\003")
  # Only a short word can be a name, an option or a delimiter.
  value = ""
  # gawk 5.2 crashes when a size that was never set is passed on.
  if (word_size[f] > 0 && word_size[f] <= 256) value = joined("word", f, word_size[f])
  here = redirection[f]
  redirection[f] = ""
  if (here == "<<" || here == "<<-") {
    heredocs[f]++
    delimiter[f, heredocs[f]] = value
    delimiter_quoted[f, heredocs[f]] = word_quoted[f]
    delimiter_tabs[f, heredocs[f]] = (here == "<<-")
  } else if (here == "<<<") {
    if (feeds_shell[f]) word_to_text(f, new_text("code"), 1)
  } else if (here == "" && wrapper_operand[f]) {
    wrapper_operand[f] = 0
  } else if (here == "") {
    words[f]++
    name = value
    sub(/^.*\//, "", name)
    # The all_commands projection uses the first executable after wrappers, their known options,
    # and assignments. The existing nested-code reader keeps its conservative wrapper scan.
    program = (words[f] == 1 || (!all_commands && wrapped[f]))
    if (joining[f]) {
      word_to_text(f, joining[f], 1)
      append(joining[f], " ")
    } else if ((program && index(joins, " " name " ")) || (name == "foreach" && calls_git[f])) joining[f] = new_text("code")
    else if (reads_code[f] && (all_commands || word_blank[f])) {
      if (!all_commands || value !~ /^[-+]/) {
        word_to_text(f, new_text("code"), 1)
        if (all_commands) reads_code[f] = runs_shell[f] = 0
      }
    }
    else if (runs_shell[f] && value ~ /^([-+][A-Za-z]*c[A-Za-z]*|--command)$/) reads_code[f] = 1
    else if (runs_shell[f] && word_blank[f] && (word[f, 1] word[f, 2]) == "--command=") word_to_text(f, new_text("code"), 3)
    else if ((!all_commands || program) &&
             (name ~ /^((ba|z|k|mk|da|a|fi|c|tc|ya)?sh|su)$/ || (words[f] == 1 && value ~ /^[$]/))) {
      runs_shell[f] = 1
      if (program) feeds_shell[f] = 1
    }
    if (words[f] == 1) {
      if (name == "git") calls_git[f] = 1
      if (index(wrappers, " " name " ")) { wrapped[f] = all_commands ? name : 1; words[f] = 0 }
      else if (all_commands && wrapped[f] == "env" &&
               (value ~ env_split_option || (word_size[f] > 256 &&
                joined("word", f, 16) ~ env_split_option))) {
        # This option splits its argument into a new executable and arguments using env's grammar.
        # Require a direct command rather than guessing at that grammar.
        print "\002split-env"
        exit
      }
      else if (value ~ /^[A-Za-z_][A-Za-z0-9_]*[+]?=/ || word_size[f] > 256) words[f] = 0
      else if (wrapped[f] && value ~ /^[-0-9]/) {
        if (all_commands && index(wrapper_values[wrapped[f]], " " value " ")) wrapper_operand[f] = 1
        words[f] = 0
      }
      else if (!word_quoted[f]) {
        if (value == "case") cases[f]++
        else if (value == "esac" && cases[f] > 0) cases[f]--
        else if (value ~ /^(!|[{]|if|then|elif|else|while|until|do)$/) words[f] = 0
      }
    }
  }
  if (here == "") after_bang[f] = 0
  word_size[f] = word_quoted[f] = word_blank[f] = 0
}

# `astray` is set once a comment or a heredoc held a quote or a backslash: the guard's views read it as
# an open quote and can misread every command after it.
function end_command(f,   i) {
  end_word(f)
  for (i = 1; i <= heredocs[f]; i++) if (feeds_shell[f] || joining[f]) delimiter_shell[f, i] = 1
  if (all_commands || hidden[f] || astray || !top[f]) print_command(joined("line", f, line_size[f]))
  if (redirected[f]) print_command(joined("rest", f, rest_size[f]))
  if (banged[f]) print_command(joined("zsh", f, rest_size[f]))
  line_size[f] = rest_size[f] = words[f] = hidden[f] = joining[f] = 0
  reads_code[f] = runs_shell[f] = feeds_shell[f] = wrapped[f] = wrapper_operand[f] = calls_git[f] = 0
  redirected[f] = banged[f] = after_bang[f] = 0
  redirection[f] = ""
}

function print_command(result) {
  # Quoted blanks are \001. The blanks around a redirection would else hide that `--notes 2>x --draft`
  # is an option and its value from a rule that counts them.
  gsub(/[ \t]+/, " ", result)
  if (result !~ programs || result in printed) return
  if (++lines_printed > max_lines) too_long()
  printed[result] = 1
  print result
}

# --- the shell's grammar, as far as it decides where a command starts and ends ---

# Reads a list of commands, OPEN substitutions deep: up to the `)` of the innermost one, or to the end
# of the text when OPEN is 0.
function commands(open,   f, c, parens, arithmetic) {
  if (open > max_open) too_long()
  f = ++frames
  top[f] = (level[current] == 0 && open == 0)
  rest_size[f] = 0   # a command can be only a redirection, and gawk 5.2 crashes on a size never set
  parens = arithmetic = 0
  # `$((…))`: a << in it shifts, and starts no heredoc.
  if (open && peek() == "(") arithmetic = 1
  while (more()) {
    c = take()
    if (c == "\\") {
      if (peek() == "\n") take()
      else if (more()) { word_quoted[f] = 1; literal(f, take()) }
    } else if (c == "'") { word_quoted[f] = 1; single_quoted(f) }
    else if (c == "\"") { word_quoted[f] = 1; double_quoted(f, "\"", open) }
    else if (c == "$") expansion(f, 0, open)
    else if (c == "`") backquoted(f, 0)
    else if (c == " " || c == "\t") { end_word(f); show(f, c) }
    else if (c == "#" && word_size[f] == 0 && !word_quoted[f]) {
      while (more() && peek() != "\n") if (take() ~ /^['"\\]$/) astray = 1
    } else if (c == "&" && peek() == ">") { end_word(f); show(f, " ") }
    else if (c == "\n") { end_command(f); read_heredocs(f) }
    else if (c == ";" || c == "&" || c == "|") end_command(f)
    else if (c == "<" || c == ">") {
      if (peek() == "(") { take(); bare(f, c); substitution(f, open) }
      else redirect(f, c, arithmetic > 0)
    } else if (c == "(") {
      end_word(f); show(f, c); parens++; words[f] = 0
      if (peek() == "(" && !arithmetic) arithmetic = parens
    } else if (c == ")") {
      end_word(f)
      if (parens > 0) {
        show(f, c)
        if (parens == arithmetic) arithmetic = 0
        parens--
      } else if (cases[f] > 0) end_command(f)
      else if (open) { end_command(f); return }
      else show(f, c)
    } else bare(f, c)
  }
  end_command(f)
}

# A redirection operator that starts with C. Its file, delimiter or text is the next word. A number, or a
# name in braces, that stands right before it is its descriptor.
function redirect(f, c, arithmetic,   operator) {
  if (word_quoted[f] && word_size[f] == 1 && word[f, 1] ~ /^[0-9]+$/) show(f, "\003")
  if (!word_quoted[f] && redirection[f] == "" && word_size[f] > 0 && word_size[f] <= 64 &&
      joined("word", f, word_size[f]) ~ /^([0-9]+|[{][A-Za-z_][^}]*[}])$/) {
    rest_size[f] -= word_size[f]
    word_size[f] = 0
  }
  end_word(f)
  redirected[f] = 1
  redirection[f] = c   # from here on, show() leaves the operator and its word out of `rest`
  show(f, c)
  operator = c
  while (peek() ~ /^[<>]$/ && length(operator) < 3) { operator = operator peek(); show(f, take()) }
  if (operator == "<<" && peek() ~ /^-/) { operator = "<<-"; show(f, take_character()) }
  else if (peek() == "&" || (peek() == "|" && c == ">")) {
    # zsh has `>&|` too.
    if (take() == "&" && c == ">" && peek() == "|") take()
    show(f, " ")
  }
  # `((` can also open two subshells, where a here-string is live.
  redirection[f] = (arithmetic && operator ~ /^<<-?$/) ? "" : operator
  if (c == ">" && peek() == "!") {
    show(f, take())
    if (peek() ~ /^[ \t]$/) { redirection[f] = ""; banged[f] = after_bang[f] = 1 }
    else keep(f, "!")
  }
}

# The bodies of the heredocs announced on the line that just ended.
function read_heredocs(f,   i, first, start, found, name, body, candidate, c) {
  for (i = 1; i <= heredocs[f]; i++) {
    name = delimiter[f, i]
    # A shell runs the body. For any other program an unquoted delimiter leaves its substitutions live.
    body = delimiter_shell[f, i] ? new_text("code") : delimiter_quoted[f, i] ? 0 : new_text("input")
    delimiter_shell[f, i] = 0
    first = at
    found = 0
    while (more()) {
      start = at
      if (delimiter_tabs[f, i]) while (peek() == "\t") at++
      for (candidate = ""; more() && peek() != "\n" && length(candidate) <= length(name); at++) candidate = candidate peek()
      if (candidate == name && (!more() || peek() == "\n")) { at++; found = 1; break }
      at = start
      do { c = take(); if (c ~ /^['"\\]$/) astray = 1; if (body) append(body, c) } while (c != "\n" && more())
    }
    # Without its end the << was a shift (`a[1<<2]=x`): what follows is code.
    if (!found) { at = first; if (body) size[body] = 0 }
  }
  heredocs[f] = 0
}

function single_quoted(f,   c) {
  while (more() && (c = take()) != "'") literal(f, c)
}

# Text in double quotes up to QUOTE, or up to the end of a heredoc's body when QUOTE is "".
function double_quoted(f, quote, open,   c) {
  while (more()) {
    c = take()
    if (c == quote) return
    if (c == "\\" && more() && index("$`\"\\\n", peek())) { c = take(); if (c != "\n") literal(f, c) }
    else if (c == "$") expansion(f, 1, open)
    else if (c == "`") backquoted(f, quote != "")
    else literal(f, c)
  }
}

# What follows a `$`; QUOTED says that it stands in double quotes.
function expansion(f, quoted, open,   c) {
  c = peek()
  if (c == "(") { take(); bare(f, "$"); substitution(f, open) }
  else if (c == "{" || (c == "[" && closes_bracket())) {
    take(); bare(f, "$"); literal(f, c); parameter(f, quoted, open + 1, c == "{" ? "}" : "]")
  }
  else if (c == "'" && !quoted) { take(); word_quoted[f] = 1; ansi_quoted(f) }
  else if (c == "\"" && !quoted) { take(); word_quoted[f] = 1; double_quoted(f, "\"", open) }
  else bare(f, "$")
}

# Whether the `[` at hand is closed within its command: to dash, `$[` is text, and hides no separator.
function closes_bracket() {
  if (bracketed != current) match_brackets()
  return (current, at) in closed
}
# Fills `closed` for the rest of the text in one pass, so that a text of many `$[` takes linear time.
function match_brackets(   i, depth, c, opened) {
  bracketed = current
  for (i = at; i <= size[current]; i++) {
    c = text[current, i]
    if (c == "[") opened[++depth] = i
    else if (c == "]") { if (depth > 0) closed[current, opened[depth--]] = 1 }
    else if (c == ";" || c == "&" || c == "|" || c == "\n") depth = 0
  }
}

# `${…}`, or the old arithmetic `$[…]`, up to LAST: quotes and substitutions in it are its own, which
# the guard's views do not follow.
function parameter(f, quoted, open, last,   c) {
  if (open > max_open) too_long()
  while (more()) {
    c = take()
    if (c == last) { literal(f, c); return }
    if (c ~ /^[ \t\n;&|"'$`\\]$/) hidden[f] = 1
    if (c == "\\" && more()) literal(f, take())
    else if (c == "'" && !quoted) single_quoted(f)
    else if (c == "\"") double_quoted(f, "\"", open)
    else if (c == "$") expansion(f, quoted, open)
    else if (c == "`") backquoted(f, quoted)
    else {
      literal(f, c)
      if (c == "[" && last == "]") parameter(f, quoted, open + 1, last)
    }
  }
}

# A substitution after its `(`: its commands are read in a frame of their own.
# One of a single word (`$(pwd)`) hides nothing from the guard's views.
function substitution(f, open,   start) {
  bare(f, "("); bare(f, ")")
  start = at
  commands(open + 1)
  if (at - start > 2) hidden[f] = 1
}

# `…`: a backslash before $, ` or \ (or " in double quotes) is removed, then the text is code.
function backquoted(f, quoted,   c, t) {
  t = new_text("code")
  while (more() && (c = take()) != "`") {
    if (c == "\\" && more() && index(quoted ? "$`\\\"" : "$`\\", peek())) c = take()
    append(t, c)
  }
  bare(f, "$"); bare(f, "("); bare(f, ")")
  if (size[t] > 1) hidden[f] = 1
}

# $'…': the escapes are decoded, a character past ASCII as ?.
function ansi_quoted(f,   c, value, digits, base, most) {
  while (more() && (c = take()) != "'") {
    if (c != "\\" || !more()) { literal(f, c); continue }
    c = take_character()
    if (c in escape) { literal(f, sprintf("%c", escape[c])); continue }
    most = (c == "x") ? 2 : (c == "u") ? 4 : (c == "U") ? 8 : (c ~ /[0-7]/) ? 3 : 0
    if (!most) { literal(f, c); continue }
    base = (most == 3) ? 8 : 16
    value = digits = 0
    if (base == 8) { value = c + 0; digits = 1 }
    while (digits < most && peek() != "" && index(substr("0123456789abcdef", 1, base), tolower(substr(peek(), 1, 1)))) {
      value = value * base + index("0123456789abcdef", tolower(take_character())) - 1
      digits++
    }
    if (!digits) { literal(f, c); continue }
    if (base == 8) value %= 256
    literal(f, value > 0 && value < 128 ? sprintf("%c", value) : "?")
  }
}
