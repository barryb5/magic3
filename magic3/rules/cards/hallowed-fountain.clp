; oracle 93024ee84964
; Hallowed Fountain
; ({T}: Add {W} or {U}.)
; As this land enters, you may pay 2 life. If you don't, it enters tapped.

; It makes {W} or {U} because it is a Plains Island, which the engine handles.
(deffacts hallowed-fountain
   (enters-tapped-unless (card hallowed-fountain) (life 2)))
