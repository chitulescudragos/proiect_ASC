.globl main
.globl memcpy
.hidden memcpy
.section .rodata
L0:
    .asciz "Salut, ASC!"
.bss
L1:
    .space 12
.text
memcpy:
    pushl %ebp
    movl %esp, %ebp
    pushl %esi
    pushl %edi
    movl 8(%ebp), %edi
    movl 12(%ebp), %esi
    movl 16(%ebp), %ecx
    movl %edi, %eax
    cld
    rep movsb
    popl %edi
    popl %esi
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $12, %esp
    pushl $12
    pushl $L0
    pushl $L1
    call memcpy
    movl %eax, (%esp)
    call puts
    xorl %eax, %eax
    leave
    ret
