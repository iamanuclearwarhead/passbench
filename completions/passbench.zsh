#compdef passbench
_arguments '1:command:(setup play stats history profiles config export reset migrate)' '*::argument:->args'
case $words[2] in
  play) _arguments '--profile[Profile]:profile:' '--attempts[Number of attempts]:count:' '--minutes[Session length]:minutes:' '--theme[Theme]:theme:(auto amber mono ascii)' ;;
  config) _arguments '--profile[Active profile]:profile:' '--theme[Theme]:theme:(auto amber mono ascii)' ;;
  setup) _arguments '--name[Profile name]:name:' ;;
esac
