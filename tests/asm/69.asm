.equ LIM, 100
.equ BLOCURI, 48
.equ OCTETI, 4 * BLOCURI

.section .rodata
citire:  .asciz "%d"
afisare: .asciz "B(%d) = %s/%s\n"
mesaj:   .asciz "Alegeți n între 0 și 100."

.bss
n:          .space 4
d:          .space 4
D:          .space OCTETI
a:          .space (LIM + 1) * OCTETI
numitor:    .space OCTETI
negativ:    .space 1

            .space 464
sfarsit_sus: .space 1
            .space 463
sfarsit_jos: .space 1

.text
.globl main
main:
    pushl %ebx
    pushl %esi
    pushl %edi

    subl $8, %esp
    pushl $n
    pushl $citire
    call scanf
    addl $16, %esp
    cmpl $1, %eax
    jne invalid
    cmpl $LIM, n
    ja invalid

    movl $D, %edi
    movl $1, D
    movl n, %ebx
    incl %ebx
factorial:
    call inmulteste
    decl %ebx
    jnz factorial

    movl $D, %esi
    movl $a, %edi
    movl $1, %ebx
diagonala:
    call imparte
    addl $OCTETI, %edi
    incl %ebx
    movl n, %eax
    incl %eax
    cmpl %eax, %ebx
    jbe diagonala

    cmpl $0, n
    je semn
    movl $1, %esi
rand:
    movl %esi, %ebx
    imull $OCTETI, %ebx, %edi
    addl $a, %edi
diferenta:
    subl $OCTETI, %edi
    xorl %edx, %edx
    movl $BLOCURI, %ecx
scade:
    movl OCTETI(%edi,%edx,4), %eax
    sbbl %eax, (%edi,%edx,4)
    incl %edx
    loop scade

    call inmulteste
    decl %ebx
    jnz diferenta

    incl %esi
    cmpl n, %esi
    jbe rand

semn:
    cmpl $1, n
    je pune_minus
    cmpl $0, a+OCTETI-4
    jns simplifica

    movl $a, %edi
    movl $BLOCURI, %ecx
    clc
modul:
    movl $0, %eax
    sbbl (%edi), %eax
    stosl
    loop modul
pune_minus:
    movb $1, negativ

simplifica:
    movl $1, numitor
    movl n, %ebx
    incl %ebx
factor:
    cmpl $1, %ebx
    jbe afiseaza
    movl %ebx, d
    movl $a, %esi
    movl $D, %edi
    call imparte

    movl %ebx, %eax
euclid:
    testl %edx, %edx
    jz reduce
    movl %edx, %ecx
    xorl %edx, %edx
    divl %ecx
    movl %ecx, %eax
    jmp euclid
reduce:
    movl %eax, %ebx
    movl %esi, %edi
    call imparte

    movl d, %eax
    xorl %edx, %edx
    divl %ebx
    movl %eax, %ebx
    movl $numitor, %edi
    call inmulteste
    movl d, %ebx
    decl %ebx
    jmp factor

afiseaza:
    movl $numitor, %esi
    movl $sfarsit_jos, %edi
    call zecimal
    movl %eax, %ebx

    movl $a, %esi
    movl $sfarsit_sus, %edi
    call zecimal
    cmpb $0, negativ
    je scrie
    decl %eax
    movb $'-', (%eax)
scrie:
    pushl %ebx
    pushl %eax
    pushl n
    pushl $afisare
    call printf
    addl $16, %esp
    xorl %eax, %eax
    jmp gata

invalid:
    subl $12, %esp
    pushl $mesaj
    call puts
    addl $16, %esp
    movl $1, %eax
gata:
    popl %edi
    popl %esi
    popl %ebx
    ret

inmulteste:
    pushl %edi
    pushl %esi
    xorl %esi, %esi
    movl $BLOCURI, %ecx
produs:
    movl (%edi), %eax
    mull %ebx
    addl %esi, %eax
    adcl $0, %edx
    movl %edx, %esi
    stosl
    loop produs
    popl %esi
    popl %edi
    ret

imparte:
    xorl %edx, %edx
    movl $BLOCURI, %ecx
cat:
    movl -4(%esi,%ecx,4), %eax
    divl %ebx
    movl %eax, -4(%edi,%ecx,4)
    loop cat
    ret

zecimal:
    pushl %ebx
    pushl %edi
    pushl %ebp
    movl %edi, %ebp
    movl $10, %ebx
cifra:
    movl %esi, %edi
    call imparte
    addb $'0', %dl
    decl %ebp
    movb %dl, (%ebp)

    movl $BLOCURI, %ecx
    xorl %eax, %eax
    repe scasl
    jne cifra
    movl %ebp, %eax
    popl %ebp
    popl %edi
    popl %ebx
    ret
