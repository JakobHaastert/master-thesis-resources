level(0..20).

unattacked_at_level(Y,L) :-
    mAtt(Y,X), arg(X), level(L), 
    not attacked_by_grounded(Y,L).

attacked_by_grounded(Y,L) :- 
    mAtt(Z,Y), grounded_at_level(Z,L).

grounded_at_level(X,L1) :- 
    level(L), L1 = L+1, level(L1), arg(X), 
    not exists_unattacked_attacker(X,L).

exists_unattacked_attacker(X,L) :- 
    mAtt(Y,X), unattacked_at_level(Y,L).

grounded_at_level(X,L1) :- grounded_at_level(X,L), 
    level(L), L1 = L+1, level(L1), arg(X).

grounded(X) :- grounded_at_level(X,20).