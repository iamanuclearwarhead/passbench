_passbench() {
  local commands='setup play stats history profiles config export reset migrate'
  COMPREPLY=( $(compgen -W "$commands --help --version" -- "${COMP_WORDS[COMP_CWORD]}") )
}
complete -F _passbench passbench
