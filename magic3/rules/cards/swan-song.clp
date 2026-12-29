; oracle 4b60ea4fa89a
; Swan Song
; Counter target enchantment, instant, or sorcery spell. Its controller creates a 2/2 blue Bird creature token with flying.

(deffacts swan-song
   (needs-target (card swan-song)))

(defrule swan-song-targets
   (picking (id ?id) (ability spell) (card swan-song))
   (stack-item (id ?p) (card ~nil) (types $? Enchantment|Instant|Sorcery $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule swan-song
   (resolving (ability spell) (card swan-song))
   (target (object ?p))
   (stack-item (id ?p) (controller ?o))
   =>
   (assert (todo (action counter) (object ?p)))
   (assert (todo (action create-token) (player ?o) (name "Bird") (types Creature) (subtypes Bird) (colors U)
                 (keywords flying) (power 2) (toughness 2))))
