.equ D, 12252240
.section .rodata
citire:
    .asciz "%d"
afisare:
    .asciz "B(%d) = %d/%d\n"
mesaj:
    .asciz "Alegeți n între 0 și 17."
.bss
n:
    .space 4
a:
    .space 18 * 4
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
    cmpl $17, n
    ja invalid
    xorl %esi, %esi
rand:
    movl $D, %eax
    xorl %edx, %edx
    leal 1(%esi), %ecx
    divl %ecx
    movl %eax, a(, %esi, 4)
    movl %esi, %ecx
    jecxz rand_gata
diferenta:
    movl a - 4(, %ecx, 4), %eax
    subl a(, %ecx, 4), %eax
    imull %ecx, %eax
    movl %eax, a - 4(, %ecx, 4)
    loop diferenta
rand_gata:
    incl %esi
    cmpl n, %esi
    jbe rand
    movl a, %edi
    cmpl $1, n
    jne simplifica
    negl %edi
simplifica:
    movl %edi, %eax
    testl %eax, %eax
    jns pozitiv
    negl %eax
pozitiv:
    movl $D, %ecx
euclid:
    xorl %edx, %edx
    divl %ecx
    movl %ecx, %eax
    movl %edx, %ecx
    testl %ecx, %ecx
    jnz euclid
    movl %eax, %ebx
    movl $D, %eax
    xorl %edx, %edx
    divl %ebx
    pushl %eax
    movl %edi, %eax
    cltd
    idivl %ebx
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
