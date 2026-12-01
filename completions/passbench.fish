complete -c passbench -f -n '__fish_use_subcommand' -a 'setup play stats history profiles config export reset migrate' -d 'Passbench command'
complete -c passbench -l help -d 'Show help'
complete -c passbench -l version -d 'Show version'
complete -c passbench -n '__fish_seen_subcommand_from play' -l profile -r
complete -c passbench -n '__fish_seen_subcommand_from play' -l attempts -r
complete -c passbench -n '__fish_seen_subcommand_from play' -l minutes -r
complete -c passbench -n '__fish_seen_subcommand_from play' -l theme -xa 'auto amber mono ascii'
