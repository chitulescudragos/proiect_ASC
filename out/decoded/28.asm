.section .rodata
citire:
    .asciz "%lld"
da:
    .asciz "PRIM"
nu:
    .asciz "NEPRIM"
.bss
n:
    .space 8
.text
.globl main
main:
    pushl %ebx
    pushl $n
    pushl $citire
    call scanf
    addl $8, %esp
    cmpl $1, %eax
    jne invalid
    cmpl $0, n + 4
    jne invalid
    cmpl $2, n
    jb neprim
    movl $2, %ebx
incearca:
    movl n, %eax
    xorl %edx, %edx
    divl %ebx
    cmpl %eax, %ebx
    ja prim
    testl %edx, %edx
    jz neprim
    incl %ebx
    jmp incearca
prim:
    movl $da, %eax
    jmp afiseaza
neprim:
    movl $nu, %eax
afiseaza:
    subl $4, %esp
    pushl %eax
    call puts
    addl $8, %esp
    xorl %eax, %eax
    popl %ebx
    ret
invalid:
    movl $1, %eax
    popl %ebx
    ret
