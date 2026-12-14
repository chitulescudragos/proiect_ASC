.data
n:
    .long 5
v:
    .long 10, 20, 30, 40, 50
.text
.globl main
main:
    leal v, %edi
    movl n, %ecx
    jecxz etexit
etloop:
    movl n, %eax
    subl %ecx, %eax
    movl (%edi, %eax, 4), %edx
element_citit:
    loop etloop
etexit:
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $128
