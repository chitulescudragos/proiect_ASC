.data
v:          .long 8, 3, 5, -4, 9, 1
.equ n, (. - v) / 4

.section .rodata
format:     .asciz "%d %d\n"
mesaj:      .asciz "Sunt necesare cel puțin două elemente."

.text
.globl main
main:
    movl $n, %ecx
    cmpl $2, %ecx
    jb prea_scurt

    movl v, %eax
    movl v+4, %edx
    cmpl %edx, %eax
    jle initializat
    xchgl %eax, %edx

initializat:
    movl $2, %ecx

parcurge:
    cmpl $n, %ecx
    jae rezultat
    cmpl %edx, v(,%ecx,4)
    jge urmator

    movl v(,%ecx,4), %edx
    cmpl %eax, %edx
    jge urmator
    xchgl %eax, %edx

urmator:
    incl %ecx
    jmp parcurge

rezultat:
    pushl %edx
    pushl %eax
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret

prea_scurt:
    subl $8, %esp
    pushl $mesaj
    call puts
    addl $12, %esp
    movl $1, %eax
    ret
