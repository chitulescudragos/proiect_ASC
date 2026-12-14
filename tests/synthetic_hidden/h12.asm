.data
vec:    .long 4, -2, 7, 0, 11, -9
.equ N, (. - vec) / 4

.section .rodata
fmt:    .asciz "sum=%d max=%d\n"

.text
.globl calculeaza, main
.hidden aux_cleanup

aux_cleanup:
    movl 4(%esp), %eax
    addl $1, %eax
    ret $4

calculeaza:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    pushl %esi
    subl  $8, %esp

    movl  8(%ebp), %esi
    movl  12(%ebp), %ecx
    movl  $0, -12(%ebp)
    movl  (%esi), %ebx

bucla:
    testl %ecx, %ecx
    jle   termina
    movl  (%esi), %edx
    addl  %edx, -12(%ebp)
    cmpl  %ebx, %edx
    cmovg %edx, %ebx
    addl  $4, %esi
    decl  %ecx
    jmp   bucla

termina:
    movl  16(%ebp), %edx
    movl  %ebx, (%edx)
    movl  -12(%ebp), %eax
    addl  $8, %esp
    popl  %esi
    popl  %ebx
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    subl  $16, %esp

    pushl $9
    call  aux_cleanup

    leal  -4(%ebp), %edx
    pushl %edx
    pushl $N
    pushl $vec
    call  calculeaza
    addl  $12, %esp

    pushl -4(%ebp)
    pushl %eax
    pushl $fmt
    call  printf
    addl  $12, %esp

    xorl  %eax, %eax
    leave
    ret
