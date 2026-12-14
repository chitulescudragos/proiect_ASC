.section .rodata
citire:
    .asciz "%lld"
afisare:
    .asciz "%u\n"
mesaj:
    .asciz "Se cere un număr natural pe 32 de biți."
.bss
n:
    .space 8
.text
.globl main
main:
    subl $4, %esp
    pushl $n
    pushl $citire
    call scanf
    addl $12, %esp
    cmpl $1, %eax
    jne invalid
    cmpl $0, n + 4
    jne invalid
    xorl %eax, %eax
    movl $32768, %ecx
incearca_bit:
    movl %eax, %edx
    orl %ecx, %edx
    imull %edx, %edx
    cmpl n, %edx
    ja treci_mai_departe
    orl %ecx, %eax
treci_mai_departe:
    shrl $1, %ecx
    jnz incearca_bit
rezultat:
    subl $4, %esp
    pushl %eax
    pushl $afisare
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
invalid:
    subl $8, %esp
    pushl $mesaj
    call puts
    addl $12, %esp
    movl $1, %eax
    ret
