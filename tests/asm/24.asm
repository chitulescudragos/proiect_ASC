.equ lungime, 12
.bss
s: .space lungime

.text
.globl main
main:
    xorl %esi, %esi
citeste:
    movl $3, %eax
    xorl %ebx, %ebx
    leal s(%esi), %ecx
    movl $lungime, %edx
    subl %esi, %edx
    int $0x80
    cmpl $-4, %eax
    je citeste
    testl %eax, %eax
    js eroare
    jz incepe_afisarea
    addl %eax, %esi
    cmpl $lungime, %esi
    jb citeste

incepe_afisarea:
    movl $s, %ecx
    movl %esi, %edx
    testl %edx, %edx
    jz gata
scrie:
    movl $4, %eax
    movl $1, %ebx
    int $0x80
    cmpl $-4, %eax
    je scrie
    testl %eax, %eax
    jle eroare
    addl %eax, %ecx
    subl %eax, %edx
    jnz scrie

gata:
    xorl %ebx, %ebx
    jmp iesire
eroare:
    movl $1, %ebx
iesire:
    movl $1, %eax
    int $0x80
