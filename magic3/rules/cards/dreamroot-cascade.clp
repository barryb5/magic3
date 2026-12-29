; oracle 3da0f016815b
; Dreamroot Cascade
; This land enters tapped unless you control two or more other lands.
; {T}: Add {G} or {U}.

(deffacts dreamroot-cascade
   (taps-for (card dreamroot-cascade) (mana G U)))

(defrule dreamroot-cascade-tapped
   (entering (line ?line) (card dreamroot-cascade) (controller ?c))
   (not (and (permanent (id ?a) (controller ?c) (types $? Land $?))
             (permanent (id ?b&~?a) (controller ?c) (types $? Land $?))))
   =>
   (propose-tapped ?line))
