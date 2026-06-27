{ in(X) : rArg(X) }.

strongly_defended(X) :- in(X), defeated(Y) : mAtt(Y,X).
defeated(Y) :- rArg(X), mAtt(Z,Y), strongly_defended(Z).

:- in(X), not strongly_defended(X).

% 5. Mapping
strongly_admissible(X) :- in(X).