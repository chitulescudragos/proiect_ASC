.equ MAX_N, 20
.bss
matrice:
    .space MAX_N * MAX_N * 4
n:
    .space 4
m:
    .space 4
u:
    .space 4
v:
    .space 4
.section .rodata
pereche:
    .asciz "%ld %ld"
primul:
    .asciz "%ld"
urmatorul:
    .asciz " %ld"
linie_noua:
    .ascii "\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi
    pushl $m
    pushl $n
    pushl $pereche
    call scanf
    addl $12, %esp
    cmpl $2, %eax
    jne eroare
    cmpl $MAX_N, n
    ja eroare
    movl m, %esi
    testl %esi, %esi
    js eroare
citeste_muchie:
    testl %esi, %esi
    jz afiseaza_matrice
    pushl $v
    pushl $u
    pushl $pereche
    call scanf
    addl $12, %esp
    cmpl $2, %eax
    jne eroare
    movl u, %eax
    movl v, %edx
    cmpl n, %eax
    jae eroare
    cmpl n, %edx
    jae eroare
    imull n, %eax
    addl v, %eax
    movl $1, matrice(, %eax, 4)
    imull n, %edx
    addl u, %edx
    movl $1, matrice(, %edx, 4)
    decl %esi
    jmp citeste_muchie
afiseaza_matrice:
    xorl %esi, %esi
linie:
    cmpl n, %esi
    je gata
    xorl %edi, %edi
coloana:
    movl %esi, %eax
    imull n, %eax
    addl %edi, %eax
    movl $primul, %edx
    testl %edi, %edi
    jz afiseaza_element
    movl $urmatorul, %edx
afiseaza_element:
    subl $4, %esp
    pushl matrice(, %eax, 4)
    pushl %edx
    call printf
    addl $12, %esp
    incl %edi
    cmpl n, %edi
    jb coloana
    subl $8, %esp
    pushl $0
    call fflush
    addl $12, %esp
    movl $4, %eax
    movl $1, %ebx
    movl $linie_noua, %ecx
    movl $1, %edx
    int $128
    incl %esi
    jmp linie
eroare:
    movl $1, %eax
    jmp iesire
gata:
    xorl %eax, %eax
iesire:
    popl %edi
    popl %esi
    popl %ebx
    leave
    ret
